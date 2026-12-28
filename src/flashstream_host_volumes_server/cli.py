
from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version

import click

from flashstream_host_volumes_server.server import run_server


DESCRIPTION = """
A lightweight host-side service that allows Flashstream containers
to communicate with the host operating system.

The server provides volume discovery and safe volume ejection
without requiring direct access to host-mounted volumes.
"""


def get_version() -> str:
    try:
        return version('flashstream-host-volumes-server')
    except PackageNotFoundError:
        return 'unknown'


@click.group(
    context_settings={
        'help_option_names': ['-h', '--help'],
    },
    invoke_without_command=True,
    no_args_is_help=False,
    help=DESCRIPTION,
)
@click.version_option(
    version=get_version(),
    prog_name='flashstream-host-volumes-server',
)
@click.pass_context
def main_cli(ctx: click.Context) -> None:
    """Flashstream Host Volumes Server."""

    if ctx.invoked_subcommand is None:
        ctx.invoke(run)


@main_cli.command()
def run() -> None:
    """Run the server in the foreground."""

    click.echo('Starting Flashstream Host Volumes Server...')
    run_server()


@main_cli.group()
def service() -> None:
    """Manage the system service."""


@service.command()
def install() -> None:
    """Install and register the system service."""

    from flashstream_host_volumes_server.service import install as install_service

    install_service()


@service.command()
def uninstall() -> None:
    """Stop and remove the system service."""

    from flashstream_host_volumes_server.service import uninstall as uninstall_service

    uninstall_service()


@service.command()
def start() -> None:
    """Start the system service."""

    from flashstream_host_volumes_server.service import start as start_service

    start_service()


@service.command()
def stop() -> None:
    """Stop the system service."""

    from flashstream_host_volumes_server.service import stop as stop_service

    stop_service()


@service.command()
def restart() -> None:
    """Restart the system service."""

    from flashstream_host_volumes_server.service import restart as restart_service

    restart_service()


@service.command()
def enable() -> None:
    """Enable automatic startup at boot."""

    from flashstream_host_volumes_server.service import enable as enable_service

    enable_service()


@service.command()
def disable() -> None:
    """Disable automatic startup at boot."""

    from flashstream_host_volumes_server.service import disable as disable_service

    disable_service()


@service.command()
def purge() -> None:
    """Remove the service and all application files."""

    from flashstream_host_volumes_server.service import purge as purge_service

    if not click.confirm(
        'This will permanently delete the service, configuration and logs. Continue?',
        default=False,
    ):
        click.echo('Purge cancelled.')
        return

    purge_service()


@service.command()
def status() -> None:
    """Show the system service status."""

    from flashstream_host_volumes_server.service import status

    status()
