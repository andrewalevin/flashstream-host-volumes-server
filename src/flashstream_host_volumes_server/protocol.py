
import re
import shlex


_KEY_RE = re.compile(r"^[a-z][a-z0-9_]*$")
_COMMAND_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")


class ProtocolError(ValueError):
    """Invalid wire-protocol request."""


def parse_request(line: str) -> tuple[str, dict[str, str]]:
    """Parse COMMAND key=value [key=value ...]. Values may be quoted."""
    if not line or any(ord(char) < 32 and char != "\t" for char in line):
        raise ProtocolError("invalid_request")

    try:
        parts = shlex.split(line, posix=True)
    except ValueError as exc:
        raise ProtocolError("invalid_quoting") from exc

    if not parts or not _COMMAND_RE.fullmatch(parts[0]):
        raise ProtocolError("invalid_command")

    command = parts[0]
    params: dict[str, str] = {}

    for item in parts[1:]:
        key, separator, value = item.partition("=")

        if not separator or not _KEY_RE.fullmatch(key):
            raise ProtocolError("invalid_parameter")

        if key in params:
            raise ProtocolError("duplicate_parameter")

        if any(ord(char) < 32 for char in value):
            raise ProtocolError("invalid_parameter")

        params[key] = value

    if "token" not in params:
        raise ProtocolError("missing_token")

    return command, params


def _format_fields(parts: list[str], fields: dict[str, object]) -> str:
    """Append validated key-value fields to a protocol message."""

    for key, value in fields.items():
        if not _KEY_RE.fullmatch(key):
            raise ValueError(f'Invalid field name: {key}')

        value = str(value)

        if any(ord(char) < 32 or ord(char) == 127 for char in value):
            raise ValueError(f'Control character in field: {key}')

        parts.append(f'{key}={shlex.quote(value)}')

    return ' '.join(parts)


def format_message(prefix: str, **fields: object) -> str:
    """Format a protocol command or message."""

    if not _COMMAND_RE.fullmatch(prefix):
        raise ValueError('Invalid message prefix')

    return _format_fields([prefix], fields)


def format_response(status: str, **params: object) -> str:
    """Format a response using status as the first field."""

    if status not in {'ok', 'error', 'volume', 'end'}:
        raise ValueError('Invalid response status')

    return _format_fields([f'status={status}'], params)