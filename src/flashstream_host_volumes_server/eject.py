
import json
import logging
import platform
import plistlib
import re
import shutil
import subprocess

from pathlib import Path


logger = logging.getLogger(__name__)


class EjectError(Exception):
    """Raised when a volume cannot be ejected."""


def run_command(
    *args: str,
    timeout: float = 30.0,
) -> subprocess.CompletedProcess[str]:
    """Execute a system command without invoking a shell."""
    try:
        return subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )

    except subprocess.TimeoutExpired as exc:
        raise EjectError(
            f'Command timed out: {args[0]}'
        ) from exc

    except OSError as exc:
        raise EjectError(
            f'Cannot execute {args[0]}: {exc}'
        ) from exc


def _check_result(
    result: subprocess.CompletedProcess[str],
    error: str,
) -> None:
    """Raise an error when a command fails."""
    if result.returncode != 0:
        raise EjectError(
            result.stderr.strip() or error
        )


def _mac_disk_info(
    path: Path,
    timeout: float,
) -> dict:
    """Get macOS disk information."""
    result = run_command(
        'diskutil',
        'info',
        '-plist',
        str(path),
        timeout=timeout,
    )

    _check_result(result, 'Cannot inspect volume')

    try:
        return plistlib.loads(result.stdout.encode())

    except (ValueError, plistlib.InvalidFileException) as exc:
        raise EjectError(
            'Invalid diskutil response'
        ) from exc


def is_mountpoint(
    path: Path,
    timeout: float = 30.0,
) -> bool:
    """Check whether path is an actual mountpoint."""
    system = platform.system()

    if system == 'Darwin':
        info = _mac_disk_info(path, timeout)
        mountpoint = info.get('MountPoint')

        return bool(mountpoint) and Path(mountpoint) == path

    if system == 'Linux':
        result = run_command(
            'findmnt',
            '--json',
            '--mountpoint',
            str(path),
            '--output',
            'TARGET',
            timeout=timeout,
        )

        if result.returncode == 1:
            return False

        _check_result(result, 'Cannot inspect mountpoint')

        try:
            filesystems = json.loads(result.stdout).get(
                'filesystems',
                [],
            )

            return any(
                item.get('target') == str(path)
                for item in filesystems
            )

        except (json.JSONDecodeError, TypeError, AttributeError) as exc:
            raise EjectError(
                'Invalid findmnt response'
            ) from exc

    raise EjectError(f'Unsupported platform: {system}')


def get_linux_device(
    path: Path,
    timeout: float = 30.0,
) -> str:
    """Resolve a mountpoint to its block device."""
    result = run_command(
        'findmnt',
        '--json',
        '--mountpoint',
        str(path),
        '--output',
        'TARGET,SOURCE',
        timeout=timeout,
    )

    _check_result(result, 'Cannot determine mounted device')

    try:
        filesystems = json.loads(result.stdout)['filesystems']
        filesystem = filesystems[0]

        if filesystem['target'] != str(path):
            raise EjectError('Mountpoint mismatch')

        device = filesystem['source']

    except (json.JSONDecodeError, KeyError, IndexError, TypeError) as exc:
        raise EjectError(
            'Invalid findmnt response'
        ) from exc

    if not isinstance(device, str) or not device.startswith('/dev/'):
        raise EjectError(
            f'Unsupported block device source: {device}'
        )

    return device


def get_linux_whole_device(
    device: str,
    timeout: float = 30.0,
) -> str:
    """Resolve a partition to its parent physical device."""
    if not shutil.which('lsblk'):
        logger.warning('lsblk is unavailable; using partition device')
        return device

    result = run_command(
        'lsblk',
        '-ndo',
        'PKNAME',
        device,
        timeout=timeout,
    )

    if result.returncode != 0:
        logger.warning(
            'Cannot determine parent device: %s',
            result.stderr.strip(),
        )
        return device

    parent = result.stdout.strip()

    return f'/dev/{parent}' if parent else device


def eject_linux(
    path: Path,
    timeout: float = 30.0,
) -> str:
    """Unmount and power off a Linux block device."""
    device = get_linux_device(path, timeout)
    whole_device = get_linux_whole_device(device, timeout)

    logger.info('Linux device: %s', device)
    logger.info('Physical device: %s', whole_device)

    result = run_command(
        'udisksctl',
        'unmount',
        '--block-device',
        device,
        timeout=timeout,
    )

    _check_result(result, 'Unmount failed')

    logger.info('Volume unmounted: %s', path)

    result = run_command(
        'udisksctl',
        'power-off',
        '--block-device',
        whole_device,
        timeout=timeout,
    )

    if result.returncode == 0:
        logger.info('Physical device powered off: %s', whole_device)
        return f'UNMOUNTED'

    logger.warning(
        'Unmounted, but power-off failed: %s',
        result.stderr.strip(),
    )

    return f'FORCE UNMOUNTED'


def eject_macos(
    path: Path,
    timeout: float = 30.0,
) -> str:
    """Eject a macOS removable disk."""
    info = _mac_disk_info(path, timeout)

    mountpoint = info.get('MountPoint')

    if not mountpoint or Path(mountpoint) != path:
        raise EjectError('Mountpoint mismatch')

    device_id = (
        info.get('ParentWholeDisk')
        or info.get('DeviceIdentifier')
    )

    if not isinstance(device_id, str) or not re.fullmatch(
        r'disk\d+(?:s\d+)?',
        device_id,
    ):
        raise EjectError('Invalid disk identifier')

    device = f'/dev/{device_id}'

    result = run_command(
        'diskutil',
        'eject',
        device,
        timeout=timeout,
    )

    if result.returncode == 0:
        return f'UNMOUNTED'

    logger.warning(
        'Eject failed, trying forced unmount: %s',
        result.stderr.strip(),
    )

    result = run_command(
        'diskutil',
        'unmount',
        'force',
        str(path),
        timeout=timeout,
    )

    if result.returncode == 0:
        logger.warning('Volume force-unmounted: %s', path)
        return f'FORCE UNMOUNTED'

    raise EjectError(
        result.stderr.strip() or 'Disk eject failed'
    )


def eject_volume(
    path: str,
    timeout: float = 30.0,
) -> str:
    """Validate and eject a mounted volume."""
    try:
        mountpoint = Path(path)

        if not mountpoint.is_absolute():
            raise EjectError(
                'Mountpoint must be an absolute path'
            )

        if not mountpoint.exists() or not mountpoint.is_dir():
            raise EjectError('Mountpoint not found')

        mountpoint = mountpoint.resolve(strict=True)

        if mountpoint == Path('/'):
            raise EjectError(
                'Root filesystem cannot be ejected'
            )

        if not is_mountpoint(mountpoint, timeout):
            raise EjectError('Path is not a mountpoint')

        logger.info('Ejecting: %s', mountpoint)

        system = platform.system()

        if system == 'Darwin':
            return eject_macos(mountpoint, timeout)

        if system == 'Linux':
            return eject_linux(mountpoint, timeout)

        raise EjectError(
            f'Unsupported platform: {system}'
        )

    except EjectError:
        raise

    except (OSError, ValueError) as exc:
        raise EjectError(str(exc)) from exc


def list_volumes(
    timeout: float = 10.0,
) -> list[dict[str, str]]:
    """Return mounted volumes on macOS or Linux."""
    system = platform.system()

    if system == 'Darwin':
        return _list_macos_volumes(timeout)

    if system == 'Linux':
        return _list_linux_volumes(timeout)

    raise EjectError(f'Unsupported platform: {system}')


def _list_macos_volumes(
    timeout: float,
) -> list[dict[str, str]]:
    """List mounted macOS volumes."""
    result = run_command(
        'mount',
        timeout=timeout,
    )

    _check_result(result, 'Cannot list mounted volumes')

    volumes = []

    for line in result.stdout.splitlines():
        device, separator, mount_info = line.partition(' on ')

        if not separator or not device.startswith('/dev/'):
            continue

        mount_point, separator, filesystem_info = mount_info.rpartition(' (')

        if not separator:
            continue

        filesystem = filesystem_info.split(',', 1)[0].rstrip(')')

        volumes.append({
            'path': mount_point,
            'device': device,
            'filesystem': filesystem,
        })

    return volumes


def _list_linux_volumes(
    timeout: float,
) -> list[dict[str, str]]:
    """List mounted block-device volumes using findmnt."""
    result = run_command(
        'findmnt',
        '--json',
        '--list',
        '--types',
        'ext2,ext3,ext4,xfs,btrfs,vfat,exfat,ntfs,ntfs3,fuseblk',
        '--output',
        'TARGET,SOURCE,FSTYPE',
        timeout=timeout,
    )

    _check_result(result, 'Cannot list mounted volumes')

    try:
        filesystems = json.loads(result.stdout).get(
            'filesystems',
            [],
        )

    except (json.JSONDecodeError, TypeError, AttributeError) as exc:
        raise EjectError(
            'Invalid findmnt response'
        ) from exc

    return [
        {
            'path': item.get('target', ''),
            'device': item.get('source', ''),
            'filesystem': item.get('fstype', ''),
        }
        for item in filesystems
        if item.get('target') and item.get('source')
    ]
