
from __future__ import annotations

import os
import plistlib
import re
import secrets
import shlex
import shutil
import subprocess
import sys

from pathlib import Path

import click

APP_NAME = 'flashstream-host-volumes-server'
PACKAGE_NAME = 'flashstream_host_volumes_server'

PYTHON = Path(sys.executable).resolve()

SERVICE_NAME = APP_NAME

LAUNCHD_LABEL = 'com.flashstream.host-volumes-server'


# Configuration paths

if sys.platform == 'darwin':
    CONFIG_DIR = Path('/Library/Application Support') / APP_NAME
else:
    CONFIG_DIR = Path('/etc') / APP_NAME

CONFIG_FILE = CONFIG_DIR / 'conf.env'


# Systemd

SYSTEMD_DIR = Path('/etc/systemd/system')
SYSTEMD_FILE = SYSTEMD_DIR / f'{SERVICE_NAME}.service'


# Launchd

LAUNCHD_DIR = Path('/Library/LaunchDaemons')
LAUNCHD_FILE = LAUNCHD_DIR / f'{LAUNCHD_LABEL}.plist'


# Logs

LOG_DIR = Path('/var/log')
LOG_FILE = LOG_DIR / f'{APP_NAME}.log'
ERROR_LOG_FILE = LOG_DIR / f'{APP_NAME}-error.log'


# Common helpers


def _platform() -> str:
    if sys.platform == 'linux':
        return 'linux'

    if sys.platform == 'darwin':
        return 'macos'

    raise RuntimeError(f'Unsupported platform: {sys.platform}')


def _require_root() -> None:
    if os.geteuid() != 0:
        raise PermissionError('Run this command with sudo')


def _run(*command: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(command, check=check)


def _require_installed() -> None:
    platform = _platform()

    service_file = (
        SYSTEMD_FILE
        if platform == 'linux'
        else LAUNCHD_FILE
    )

    if not service_file.is_file():
        raise FileNotFoundError(
            f'System service is not installed: {service_file}'
        )


def _check_installation() -> None:
    if not PYTHON.is_file():
        raise FileNotFoundError(
            f'Python executable not found: {PYTHON}'
        )

    print(f'Python interpreter: {PYTHON}')


# Configuration


def _ensure_config() -> None:
    """Create configuration interactively if it does not exist."""

    CONFIG_DIR.mkdir(
        parents=True,
        exist_ok=True,
        mode=0o700,
    )

    if CONFIG_DIR.is_symlink() or not CONFIG_DIR.is_dir():
        raise RuntimeError(
            f'Invalid configuration directory: {CONFIG_DIR}'
        )

    CONFIG_DIR.chmod(0o700)
    os.chown(CONFIG_DIR, 0, 0)

    if CONFIG_FILE.exists() or CONFIG_FILE.is_symlink():
        if CONFIG_FILE.is_symlink() or not CONFIG_FILE.is_file():
            raise RuntimeError(
                f'Invalid configuration file: {CONFIG_FILE}'
            )

        CONFIG_FILE.chmod(0o600)
        os.chown(CONFIG_FILE, 0, 0)

        print(f'Configuration already exists: {CONFIG_FILE}')
        return

    print('Configuration file does not exist.')
    print()

    configure = click.confirm(
        'Configure server settings now?',
        default=True,
    )

    if configure:
        host = click.prompt(
            'HOST',
            default='127.0.0.1',
        )

        port = click.prompt(
            'PORT',
            default=8765,
            type=click.IntRange(1, 65535),
        )

        log_level = click.prompt(
            'LOG_LEVEL',
            default='INFO',
            type=click.Choice(
                ['DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL'],
                case_sensitive=False,
            ),
        ).upper()

        token = click.prompt(
            'TOKEN (leave empty to generate)',
            default='',
            show_default=False,
            hide_input=True,
        )

    else:
        host = '127.0.0.1'
        port = 8765
        log_level = 'INFO'
        token = ''

    if not host or any(char.isspace() for char in host):
        raise click.ClickException('Invalid HOST value.')

    if not token:
        token = secrets.token_urlsafe(32)

    if any(char.isspace() for char in token):
        raise click.ClickException('TOKEN must not contain whitespace.')

    config = (
        f'FLASHSTREAM_HOST_VOLUMES_SERVER_HOST={host}\n'
        f'FLASHSTREAM_HOST_VOLUMES_SERVER_PORT={port}\n'
        f'FLASHSTREAM_HOST_VOLUMES_SERVER_LOG_LEVEL={log_level}\n'
        f'FLASHSTREAM_HOST_VOLUMES_SERVER_TOKEN={token}\n'
    )

    fd = os.open(
        CONFIG_FILE,
        os.O_WRONLY | os.O_CREAT | os.O_EXCL,
        0o600,
    )

    with os.fdopen(fd, 'w', encoding='utf-8') as file:
        file.write(config)
        file.flush()
        os.fsync(file.fileno())

    os.chown(CONFIG_FILE, 0, 0)
    CONFIG_FILE.chmod(0o600)

    print()
    print(f'Configuration created: {CONFIG_FILE}')


def _print_configuration() -> None:
    """Display configuration values required by the client."""

    environment = _read_environment()

    print()
    print('Server configuration:')
    print()

    for key, value in environment.items():
        print(f'{key}={value}')

    print()


def _read_environment() -> dict[str, str]:
    """Read KEY=VALUE configuration for launchd."""

    environment: dict[str, str] = {}

    for line_number, line in enumerate(
        CONFIG_FILE.read_text(encoding='utf-8').splitlines(),
        start=1,
    ):
        line = line.strip()

        if not line or line.startswith('#'):
            continue

        if line.startswith('export '):
            line = line[7:].lstrip()

        if '=' not in line:
            raise ValueError(
                f'Invalid configuration at line {line_number}'
            )

        key, value = line.split('=', 1)
        key = key.strip()

        if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', key):
            raise ValueError(
                f'Invalid environment variable at line {line_number}: {key}'
            )

        try:
            parsed = shlex.split(value, comments=True)
        except ValueError as exc:
            raise ValueError(
                f'Invalid configuration at line {line_number}: {exc}'
            ) from exc

        environment[key] = ' '.join(parsed)

    return environment


# Linux / systemd


def _install_linux() -> None:
    SYSTEMD_DIR.mkdir(parents=True, exist_ok=True)

    unit = f"""\
[Unit]
Description=Flashstream Host Volumes Server
After=network.target

[Service]
Type=simple
User=root
WorkingDirectory=/
EnvironmentFile={SYSTEMD_FILE.parent.parent / APP_NAME / 'conf.env'}
ExecStart="{PYTHON}" -m {PACKAGE_NAME} run
Restart=on-failure
RestartSec=5
KillSignal=SIGTERM
TimeoutStopSec=30

[Install]
WantedBy=multi-user.target
"""

    SYSTEMD_FILE.write_text(unit, encoding='utf-8')
    SYSTEMD_FILE.chmod(0o644)

    _run('systemctl', 'daemon-reload')

    print('Systemd service installed successfully.')


def _start_linux() -> None:
    _run('systemctl', 'start', SERVICE_NAME)


def _stop_linux() -> None:
    _run('systemctl', 'stop', SERVICE_NAME)


def _restart_linux() -> None:
    _run('systemctl', 'restart', SERVICE_NAME)


def _enable_linux() -> None:
    _run('systemctl', 'enable', SERVICE_NAME)


def _disable_linux() -> None:
    _run('systemctl', 'disable', SERVICE_NAME)


def _uninstall_linux() -> None:
    subprocess.run(
        ['systemctl', 'disable', '--now', SERVICE_NAME],
        check=False,
    )

    SYSTEMD_FILE.unlink(missing_ok=True)

    _run('systemctl', 'daemon-reload')

    subprocess.run(
        ['systemctl', 'reset-failed', SERVICE_NAME],
        check=False,
    )

    print('Systemd service removed successfully.')


# macOS / launchd


def _launchd_is_loaded() -> bool:
    result = subprocess.run(
        ['launchctl', 'print', f'system/{LAUNCHD_LABEL}'],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )

    return result.returncode == 0


def _install_macos() -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)

    plist = {
        'Label': LAUNCHD_LABEL,
        'ProgramArguments': [
            str(PYTHON),
            '-m',
            PACKAGE_NAME,
            'run',
        ],
        'WorkingDirectory': '/',
        'EnvironmentVariables': _read_environment(),
        'RunAtLoad': True,
        'KeepAlive': True,
        'ProcessType': 'Background',
        'ThrottleInterval': 5,
        'StandardOutPath': str(LOG_FILE),
        'StandardErrorPath': str(ERROR_LOG_FILE),
    }

    LAUNCHD_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    LAUNCHD_FILE.write_bytes(
        plistlib.dumps(plist, sort_keys=True)
    )

    os.chown(LAUNCHD_FILE, 0, 0)
    LAUNCHD_FILE.chmod(0o644)

    print('LaunchDaemon installed successfully.')
    print(f'Logs: {LOG_FILE}')
    print(f'Errors: {ERROR_LOG_FILE}')


def _start_macos() -> None:
    if not _launchd_is_loaded():
        _run(
            'launchctl',
            'bootstrap',
            'system',
            str(LAUNCHD_FILE),
        )

    _run(
        'launchctl',
        'kickstart',
        f'system/{LAUNCHD_LABEL}',
    )


def _stop_macos() -> None:
    if _launchd_is_loaded():
        _run(
            'launchctl',
            'bootout',
            f'system/{LAUNCHD_LABEL}',
        )


def _restart_macos() -> None:
    if not _launchd_is_loaded():
        _start_macos()
        return

    _run(
        'launchctl',
        'kickstart',
        '-k',
        f'system/{LAUNCHD_LABEL}',
    )


def _enable_macos() -> None:
    _run(
        'launchctl',
        'enable',
        f'system/{LAUNCHD_LABEL}',
    )


def _disable_macos() -> None:
    _run(
        'launchctl',
        'disable',
        f'system/{LAUNCHD_LABEL}',
    )


def _uninstall_macos() -> None:
    if _launchd_is_loaded():
        _run(
            'launchctl',
            'bootout',
            f'system/{LAUNCHD_LABEL}',
        )

    # Clear the persistent launchd disabled override.
    _run(
        'launchctl',
        'enable',
        f'system/{LAUNCHD_LABEL}',
    )

    LAUNCHD_FILE.unlink(missing_ok=True)

    print('LaunchDaemon removed successfully.')


# Public API


def install() -> None:
    """Install the system service."""

    _require_root()

    platform = _platform()

    print('Installing Flashstream Host Volumes Server...')
    print()

    _check_installation()
    _ensure_config()

    if platform == 'linux':
        _install_linux()
    else:
        _install_macos()

    print()
    print('Installation completed successfully.')

    _print_configuration()

    print('Next steps:')
    print('  sudo flashstream-host-volumes-server service enable')
    print('  sudo flashstream-host-volumes-server service start')


def uninstall() -> None:
    """Stop and remove the system service."""

    _require_root()

    platform = _platform()

    if platform == 'linux':
        _uninstall_linux()
    else:
        _uninstall_macos()

    print()
    print('Configuration preserved:')
    print(f'  {CONFIG_FILE}')


def _execute(operation: str) -> None:
    platform = _platform()

    handlers = {
        'start': {
            'linux': _start_linux,
            'macos': _start_macos,
        },
        'stop': {
            'linux': _stop_linux,
            'macos': _stop_macos,
        },
        'restart': {
            'linux': _restart_linux,
            'macos': _restart_macos,
        },
        'enable': {
            'linux': _enable_linux,
            'macos': _enable_macos,
        },
        'disable': {
            'linux': _disable_linux,
            'macos': _disable_macos,
        },
    }

    _require_installed()
    handlers[operation][platform]()


def start() -> None:
    """Start the system service."""

    _require_root()
    _execute('start')


def stop() -> None:
    """Stop the system service."""

    _require_root()
    _execute('stop')


def restart() -> None:
    """Restart the system service."""

    _require_root()
    _execute('restart')


def enable() -> None:
    """Enable automatic startup at boot."""

    _require_root()
    _execute('enable')


def disable() -> None:
    """Disable automatic startup at boot."""

    _require_root()
    _execute('disable')


def purge() -> None:
    """Remove all application files, including configuration and logs."""

    _require_root()

    platform = _platform()

    print('Purging Flashstream Host Volumes Server...')
    print()

    # Remove the system service.
    if platform == 'linux':
        _uninstall_linux()
    else:
        _uninstall_macos()

    # Remove configuration directory.
    if CONFIG_DIR.is_symlink():
        raise RuntimeError(
            f'Refusing to remove symlink: {CONFIG_DIR}'
        )

    if CONFIG_DIR.exists():
        shutil.rmtree(CONFIG_DIR)
        print(f'Removed: {CONFIG_DIR}')

    # Remove application log files.
    for path in (LOG_FILE, ERROR_LOG_FILE):
        if path.is_file() and not path.is_symlink():
            path.unlink()
            print(f'Removed: {path}')

    print()
    print('Purge completed successfully.')

def status() -> None:
    """Display the system service status."""

    platform = _platform()

    service_file = (
        SYSTEMD_FILE
        if platform == 'linux'
        else LAUNCHD_FILE
    )

    if not service_file.is_file():
        print('System service is not installed.')
        return

    if platform == 'linux':
        subprocess.run(
            ['systemctl', 'status', '--no-pager', SERVICE_NAME],
            check=False,
        )

    else:
        subprocess.run(
            ['launchctl', 'print', f'system/{LAUNCHD_LABEL}'],
            check=False,
        )


