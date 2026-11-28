"""A local stand-in for healthchecks.io: records every ping (method, path, body)."""

import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class PingServer:
    def __init__(self):
        self.pings: list[tuple[str, str, str]] = []
        pings = self.pings

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                size = int(self.headers.get("Content-Length") or 0)
                pings.append(("POST", self.path, self.rfile.read(size).decode()))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"OK")

            def do_GET(self):
                pings.append(("GET", self.path, ""))
                self.send_response(200)
                self.end_headers()

            def log_message(self, *args):
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def paths(self) -> list[str]:
        return [p for _, p, _ in self.pings]

    def body(self, path: str) -> str:
        return next(b for _, p, b in self.pings if p == path)

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def closed_port_url() -> str:
    """A URL nothing listens on: the port was bound, then released."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    return f"http://127.0.0.1:{port}/hc"


class SilentServer:
    """Accepts TCP connections (kernel backlog) and never answers: a hanging ping endpoint."""

    def __init__(self):
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(16)
        self.url = f"http://127.0.0.1:{self.sock.getsockname()[1]}/hc"

    def close(self):
        self.sock.close()
