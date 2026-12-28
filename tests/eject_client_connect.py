from _shared_client_connection import client_send_command

PATH = '/Volumes/TRANS2GB'

client_send_command(f'EJECT path={PATH}')