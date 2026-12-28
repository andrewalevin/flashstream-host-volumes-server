import hashlib
import os
import socket

from dotenv import load_dotenv

load_dotenv()

HOST = os.getenv('FLASHSTREAM_HOST_VOLUMES_SERVER_HOST', '127.0.0.1')
PORT = int(os.getenv('FLASHSTREAM_HOST_VOLUMES_SERVER_PORT', '8765'))
TOKEN = os.getenv('FLASHSTREAM_HOST_VOLUMES_SERVER_TOKEN', '')

def client_send_command(command: str):
    token_hashed = hashlib.sha256(TOKEN.encode('utf-8')).hexdigest()

    request = f'{command} token={token_hashed}\n'

    with socket.create_connection((HOST, PORT)) as s:
        s.sendall(request.encode('utf-8'))
        res = s.makefile('r', encoding='utf-8').readline().strip()
        print(res)