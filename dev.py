"""Local development server.  Run:  python dev.py   ->  http://localhost:8000"""
from __future__ import annotations

import sys
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIServer, make_server

from app import app


class ThreadedServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True


def main(port: int = 8000) -> None:
    with make_server("", port, app, server_class=ThreadedServer) as server:
        print(f"Excel Data Explorer running at http://localhost:{port}  (Ctrl+C to stop)")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 8000)
