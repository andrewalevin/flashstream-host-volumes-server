
import os

from dataclasses import dataclass

PROJECT_ENVS_NAME = 'FLASHSTREAM_HOST_VOLUMES_SERVER'

@dataclass(frozen=True, slots=True)
class Config:
    host: str = '127.0.0.1'
    port: int = 8765
    connection_timeout: float = 10.0
    command_timeout: float = 30.0
    max_connections: int = 16
    max_request_size: int = 4096
    log_level: str = 'INFO'
    token: str = ''

    @classmethod
    def from_env(cls) -> 'Config':
        """Load configuration from environment variables."""

        return cls(
            host=os.getenv(f'{PROJECT_ENVS_NAME}_HOST', '127.0.0.1'),
            port=int(os.getenv(f'{PROJECT_ENVS_NAME}_PORT', '8765')),
            connection_timeout=float(
                os.getenv(f'{PROJECT_ENVS_NAME}_CONNECTION_TIMEOUT', '10')
            ),
            command_timeout=float(
                os.getenv(f'{PROJECT_ENVS_NAME}_COMMAND_TIMEOUT', '30')
            ),
            max_connections=int(
                os.getenv(f'{PROJECT_ENVS_NAME}_MAX_CONNECTIONS', '16')
            ),
            max_request_size=int(
                os.getenv(f'{PROJECT_ENVS_NAME}_MAX_REQUEST_SIZE', '4096')
            ),
            log_level=os.getenv(f'{PROJECT_ENVS_NAME}_LOG_LEVEL', 'INFO').upper(),
            token=os.getenv(f'{PROJECT_ENVS_NAME}_TOKEN', ''),
        )


def validate_config(config: Config) -> None:
    """Validate application configuration."""

    if not config.host:
        raise ValueError(f'{PROJECT_ENVS_NAME}_HOST cannot be empty')

    if not 1 <= config.port <= 65535:
        raise ValueError(f'{PROJECT_ENVS_NAME}_PORT must be between 1 and 65535')

    if config.connection_timeout <= 0:
        raise ValueError(f'{PROJECT_ENVS_NAME}_CONNECTION_TIMEOUT must be positive')

    if config.command_timeout <= 0:
        raise ValueError(f'{PROJECT_ENVS_NAME}_COMMAND_TIMEOUT must be positive')

    if config.max_connections < 1:
        raise ValueError(f'{PROJECT_ENVS_NAME}_MAX_CONNECTIONS must be positive')

    if not 64 <= config.max_request_size <= 65536:
        raise ValueError(f'{PROJECT_ENVS_NAME}_MAX_REQUEST_SIZE must be between 64 and 65536')

    if config.log_level not in {'DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL'}:
        raise ValueError(f'Invalid {PROJECT_ENVS_NAME}_LOG_LEVEL')

    if '\n' in config.token or '\r' in config.token:
        raise ValueError(f'{PROJECT_ENVS_NAME}_TOKEN cannot contain newline characters')
