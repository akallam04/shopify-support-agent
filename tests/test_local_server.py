import socket
import threading
from http.server import BaseHTTPRequestHandler

from scripts.local_server import LocalServer

BURST = 40


class Empty(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(204)
        self.end_headers()

    def log_message(self, *args: object) -> None:
        pass


def answer(conn: socket.socket) -> bytes:
    conn.sendall(b"GET / HTTP/1.0\r\nHost: localhost\r\n\r\n")
    data = b""
    while chunk := conn.recv(4096):
        data += chunk
    return data


def test_every_connection_in_a_burst_gets_an_answer_once_the_server_starts_accepting() -> None:
    server = LocalServer(("127.0.0.1", 0), Empty)
    conns = []
    try:
        conns = [socket.create_connection(server.server_address, timeout=5) for _ in range(BURST)]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        answers = [answer(conn) for conn in conns]
        assert all(a.startswith(b"HTTP/1.0 204") for a in answers)
    finally:
        for conn in conns:
            conn.close()
        server.shutdown()
        server.server_close()
