import click

from flashstream_host_volumes_server.cli import main_cli


def main() -> None:
    main_cli()

if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        click.echo('\nServer interrupted.', err=True)
        raise SystemExit(130) from None
