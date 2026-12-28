# Flashstream Host Volumes Server

A lightweight host-side TCP server that allows Flashstream containers to communicate with the host operating system.

The server provides:

- Removable volume discovery.
- Safe volume ejection.
- Host platform detection.
- Token-based authentication.
- Linux (`systemd`) and macOS (`launchd`) service management.

## Requirements

- Python 3.11+
- macOS or Linux
- Root privileges for system service installation and management

## Installation

Install the package:

```bash
pip install flashstream-host-volumes-server
```

Check the available commands:

```bash
flashstream-host-volumes-server --help
```

Show the installed version:

```bash
flashstream-host-volumes-server --version
```

## CLI commands

### Run the server manually

Run the server in the foreground:

```bash
flashstream-host-volumes-server run
```

This uses environment variables from the current shell.

### Install the system service

```bash
sudo flashstream-host-volumes-server service install
```

During installation, if the configuration file does not exist, you will be asked whether you want to configure the server manually.

You can configure:

| Variable | Default | Description |
|---|---|---|
| `HOST` | `127.0.0.1` | Server listening address |
| `PORT` | `8765` | TCP listening port |
| `LOG_LEVEL` | `INFO` | Logging level |
| `TOKEN` | Generated automatically | Authentication token |

If no token is provided, a secure random token is generated automatically.

After installation, the configuration variables are printed to the terminal. Save the token and use the same value in your client configuration.

Configuration file locations:

**macOS**

```text
/Library/Application Support/flashstream-host-volumes-server/conf.env
```

**Linux**

```text
/etc/flashstream-host-volumes-server/conf.env
```

Existing configuration files are preserved during subsequent installations.

### Enable automatic startup

```bash
sudo flashstream-host-volumes-server service enable
```

### Start the service

```bash
sudo flashstream-host-volumes-server service start
```

### Stop the service

```bash
sudo flashstream-host-volumes-server service stop
```

### Restart the service

```bash
sudo flashstream-host-volumes-server service restart
```

### Disable automatic startup

```bash
sudo flashstream-host-volumes-server service disable
```

### Check service status

```bash
sudo flashstream-host-volumes-server service status
```

### Uninstall the service

```bash
sudo flashstream-host-volumes-server service uninstall
```

This stops and removes the system service but preserves the configuration file and logs.

### Completely remove the installation

```bash
sudo flashstream-host-volumes-server service purge
```

This removes:

- The system service configuration (`systemd` unit or `launchd` plist).
- The application configuration directory.
- The authentication token.
- Application log files.

The Python package itself is not uninstalled by this command.

## Configuration

The server reads the following environment variables:

| Variable | Default | Description |
|---|---|---|
| `FLASHSTREAM_HOST_VOLUMES_SERVER_HOST` | `127.0.0.1` | Listening address |
| `FLASHSTREAM_HOST_VOLUMES_SERVER_PORT` | `8765` | Listening port |
| `FLASHSTREAM_HOST_VOLUMES_SERVER_LOG_LEVEL` | `INFO` | Logging level |
| `FLASHSTREAM_HOST_VOLUMES_SERVER_TOKEN` | Empty | Authentication token |

Example:

```dotenv
FLASHSTREAM_HOST_VOLUMES_SERVER_HOST=127.0.0.1
FLASHSTREAM_HOST_VOLUMES_SERVER_PORT=8765
FLASHSTREAM_HOST_VOLUMES_SERVER_LOG_LEVEL=INFO
FLASHSTREAM_HOST_VOLUMES_SERVER_TOKEN=your_generated_token
```

## Client testing

The following examples use Python sockets to communicate with the server.

Install the testing dependency:

```bash
pip install python-dotenv
```

### Shared client connection

Create `_shared_client_connection.py`:

```python
import hashlib
import os
import socket

from dotenv import load_dotenv

load_dotenv()

HOST = os.getenv(
    'FLASHSTREAM_HOST_VOLUMES_SERVER_HOST',
    '127.0.0.1',
)

PORT = int(os.getenv(
    'FLASHSTREAM_HOST_VOLUMES_SERVER_PORT',
    '8765',
))

TOKEN = os.getenv(
    'FLASHSTREAM_HOST_VOLUMES_SERVER_TOKEN',
    '',
)


def client_send_command(command: str) -> None:
    if not TOKEN:
        raise RuntimeError('Authentication token is not configured.')

    token_hashed = hashlib.sha256(
        TOKEN.encode('utf-8')
    ).hexdigest()

    request = f'{command} token={token_hashed}\n'

    with socket.create_connection((HOST, PORT), timeout=5) as s:
        s.sendall(request.encode('utf-8'))

        response = s.makefile(
            'r',
            encoding='utf-8',
        ).readline().strip()

        print(response)
```

The client hashes the authentication token using SHA-256 before sending it to the server.

### Environment configuration

Create a `.env` file in the same directory:

```dotenv
FLASHSTREAM_HOST_VOLUMES_SERVER_HOST=127.0.0.1
FLASHSTREAM_HOST_VOLUMES_SERVER_PORT=8765
FLASHSTREAM_HOST_VOLUMES_SERVER_TOKEN=your_generated_token
```

Use the actual token printed during server installation.

### PING

Create `ping_client_connect.py`:

```python
from _shared_client_connection import client_send_command

client_send_command('PING')
```

Run:

```bash
python ping_client_connect.py
```

Expected response:

```text
status=ok action=PING message=PONG
```

### STATUS

Create `status_client_connect.py`:

```python
from _shared_client_connection import client_send_command

client_send_command('STATUS')
```

Run:

```bash
python status_client_connect.py
```

Expected response on macOS:

```text
status=ok action=STATUS platform=Darwin
```

On Linux, the platform will be `Linux`.

### VOLUMES

Create `volumes_client_connect.py`:

```python
from _shared_client_connection import client_send_command

client_send_command('VOLUMES')
```

Run:

```bash
python volumes_client_connect.py
```

The server returns the list of detected volumes in JSON format.

Example:

```text
status=ok action=VOLUMES volumes=[...]
```

### EJECT

Create `eject_client_connect.py`:

```python
from _shared_client_connection import client_send_command

PATH = '/Volumes/TRANS2GB'

client_send_command(f'EJECT path={PATH}')
```

Run:

```bash
python eject_client_connect.py
```

The server attempts to eject the specified volume.

Example response:

```text
status=ok action=EJECT path=/Volumes/TRANS2GB message=...
```

Use an actual mounted volume path returned by the `VOLUMES` command.

## Protocol

The server accepts one command per TCP connection.

Each request must end with a newline character:

```text
COMMAND parameter=value token=SHA256_HASH\n
```

Supported commands:

| Command | Parameters | Description |
|---|---|---|
| `PING` | None | Check server availability |
| `STATUS` | None | Get host platform information |
| `VOLUMES` | None | List available volumes |
| `EJECT` | `path` | Eject a volume |

Authentication is required for every command.

The token sent by the client must be the SHA-256 hexadecimal digest of the configured server token.

## Troubleshooting

### Check whether the service is running

macOS:

```bash
sudo launchctl print system/com.flashstream.host-volumes-server
```

Linux:

```bash
sudo systemctl status flashstream-host-volumes-server
```

### View logs

macOS:

```bash
tail -f /var/log/flashstream-host-volumes-server.log
```

```bash
tail -f /var/log/flashstream-host-volumes-server-error.log
```

Linux:

```bash
journalctl -u flashstream-host-volumes-server -f
```

### Check the TCP port

```bash
nc -vz 127.0.0.1 8765
```

### Authentication errors

Make sure that:

1. The client uses the same token as the server configuration.
2. The client hashes the token using SHA-256.
3. The `.env` file contains the correct `FLASHSTREAM_HOST_VOLUMES_SERVER_TOKEN`.
4. The server is running with the expected configuration.

### Connection errors

Check the configured host and port, then verify that the service is running.

---

## License

See the repository license file.