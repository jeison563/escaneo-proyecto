import socket
import sys

TOKEN = b"PON_AQUI_TU_SOCKET_AUTH_TOKEN"   # el mismo valor exacto que tienes en .env
dominio = sys.argv[1].encode() if len(sys.argv) > 1 else b"ejemplo.com"

sock = socket.create_connection(("localhost", 9000))
sock.sendall(TOKEN)
sock.sendall(f"{len(dominio):08d}".encode())
sock.sendall(dominio)
print(sock.recv(1024).decode())
sock.close()