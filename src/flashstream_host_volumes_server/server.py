
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import platform
import signal
import socket
import socketserver
import sys
import threading

from flashstream_host_volumes_server.config import Config, validate_config
from flashstream_host_volumes_server.eject import EjectError, eject_volume, list_volumes
from flashstream_host_volumes_server.protocol import ProtocolError, parse_request, format_response

import logging
from .logmaster import *
logger = logging.getLogger(__name__)


class EjectRequestHandler(socketserver.StreamRequestHandler):
    server: EjectTCPServer

    def setup(self) -> None:
        super().setup()
        self.connection.settimeout(
            self.server.config.connection_timeout
        )

    def reply(self, message: str) -> None:
        self.wfile.write(f'{message}\n'.encode('utf-8'))
        self.wfile.flush()

    def try_reply(self, message: str) -> None:
        try:
            self.reply(message)
        except OSError:
            logger.debug('Client disconnected: %s', self.client_address[0])

    def read_line(self) -> str | None:
        max_size = self.server.config.max_request_size
        raw = self.rfile.readline(max_size + 1)

        if not raw:
            return None

        if len(raw) > max_size:
            self.reply(format_response('error', message='request_too_large'))
            return None

        if not raw.endswith(b'\n'):
            self.reply(format_response('error', message='incomplete_request'))
            return None

        try:
            line = raw.decode('utf-8').rstrip('\r\n')
        except UnicodeDecodeError:
            self.reply(format_response('error', message='invalid_encoding'))
            return None

        if not line:
            self.reply(format_response('error', message='invalid_request'))
            return None

        return line

    def handle(self) -> None:
        peer = self.client_address[0]
        command = 'UNKNOWN'

        logger.info('Connection from %s', peer)

        try:
            line = self.read_line()

            if line is None:
                return

            command, params = parse_request(line)

            supplied_token_hashed = params.pop('token', None)
            expected_token_hashed = hashlib.sha256(self.server.config.token.encode('utf-8')).hexdigest()

            if (
                supplied_token_hashed is None
                or not hmac.compare_digest(
                    supplied_token_hashed.encode('utf-8'),
                    expected_token_hashed.encode('utf-8'),
                )
            ):
                self.reply(format_response('error', action=command, message='unauthorized'))
                return

            handlers = {
                'PING': self._handle_ping,
                'STATUS': self._handle_status,
                'VOLUMES': self._handle_volumes,
                'EJECT': self._handle_eject,
            }

            handler = handlers.get(command)

            if handler is None:
                self.reply(format_response('error', action=command, message='unknown_command'))
                return

            logger.info('Request from %s: %s', peer, command)
            handler(params)

        except ProtocolError as exc:
            self.try_reply(format_response('error', action=command, message=str(exc)))

        except EjectError as exc:
            logger.warning(
                'Storage operation failed from %s: %s',
                peer,
                exc,
            )
            self.try_reply(format_response('error', action=command, message=str(exc)))

        except TimeoutError:
            logger.warning('Connection timed out: %s', peer)

        except OSError:
            logger.debug(
                'Connection error: %s',
                peer,
                exc_info=True,
            )

        except Exception:
            logger.exception('Unexpected handler error from %s', peer)
            self.try_reply(format_response('error', action=command, message='internal_error'))

    @staticmethod
    def require_params(
        params: dict[str, str],
        allowed: set[str],
        required: set[str] | None = None,
    ) -> None:
        if params.keys() - allowed:
            raise ProtocolError('unknown_parameter')

        if required and required - params.keys():
            raise ProtocolError('missing_parameter')

    def _handle_ping(self, params: dict[str, str]) -> None:
        self.require_params(params, set())
        self.reply(
            format_response(
                'ok',
                action='PING',
                message='PONG'
            ))

    def _handle_status(self, params: dict[str, str]) -> None:
        self.require_params(params, set())

        self.reply(
            format_response(
                'ok',
                action='STATUS',
                platform=self.server.platform,
            )
        )

    def _handle_volumes(self, params: dict[str, str]) -> None:
        self.require_params(params, set())

        volumes = list_volumes(
            self.server.config.command_timeout
        )

        self.reply(
            format_response(
                'ok',
                action='VOLUMES',
                volumes=json.dumps(
                    volumes,
                    ensure_ascii=False,
                    separators=(',', ':'),
                ),
            )
        )

    def _handle_eject(self, params: dict[str, str]) -> None:
        self.require_params(params, {'path'})

        path = params['path']

        message = eject_volume(
            path,
            self.server.config.command_timeout,
        )

        self.reply(
            format_response(
                'ok',
                action='EJECT',
                path=path,
                message=message
            )
        )

class EjectTCPServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = False
    block_on_close = True

    def __init__(
        self,
        address: tuple[str, int],
        config: Config,
    ) -> None:
        self.config = config
        self.platform = platform.system()

        if self.platform not in {'Darwin', 'Linux'}:
            raise RuntimeError(
                f'Unsupported platform: {self.platform}'
            )

        self._slots = threading.BoundedSemaphore(
            config.max_connections
        )

        super().__init__(address, EjectRequestHandler)

    def process_request(
        self,
        request: socket.socket,
        client_address: tuple[str, int],
    ) -> None:
        if not self._slots.acquire(blocking=False):
            logger.warning(
                'Connection limit reached: %s',
                client_address[0],
            )

            try:
                request.sendall(b'ERROR message=server_busy\n')
            except OSError:
                pass

            self.shutdown_request(request)
            return

        try:
            super().process_request(request, client_address)
        except Exception:
            self._slots.release()
            raise

    def process_request_thread(
        self,
        request: socket.socket,
        client_address: tuple[str, int],
    ) -> None:
        try:
            super().process_request_thread(
                request,
                client_address,
            )
        finally:
            self._slots.release()



def run_server() -> None:
    try:
        config = Config.from_env()
        validate_config(config)

    except (ValueError, OSError) as exc:
        print(f'Configuration error: {exc}', file=sys.stderr)
        raise SystemExit(1)

    stop_event = threading.Event()
    server = None
    server_thread = None

    def handle_signal(signum, frame):
        logger.info(
            '🛑 Received signal: %s',
            signal.Signals(signum).name,
        )
        stop_event.set()

    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTSTP, handle_signal)

    try:
        server = EjectTCPServer(
            (config.host, config.port),
            config,
        )

        logger.info('🚀 Flashstream Host started')
        logger.info('🖥️ Platform: %s', server.platform)
        logger.info('🌐 Listening on %s:%s', config.host, config.port)
        logger.info('⏱️ Connection timeout: %ss', config.connection_timeout)
        logger.info('🔌 Maximum connections: %s', config.max_connections)
        logger.info(
            '🔐 Authentication: %s',
            'enabled' if config.token else 'disabled',
        )

        server_thread = threading.Thread(
            target=server.serve_forever,
            kwargs={'poll_interval': 0.5},
            name='flashstream-host-volumes-server',
            daemon=False,
        )

        server_thread.start()

        logger.info('✅ Server is ready')

        stop_event.wait()

    except OSError:
        logger.exception('❌ Cannot start Flashstream Host')
        raise SystemExit(1)

    finally:
        if server is not None:
            logger.info('🛑 Shutting down server')

            server.shutdown()
            server.server_close()

            if server_thread is not None:
                server_thread.join()

            logger.info('👋 Flashstream Host stopped')
