"""Local development server: serves frontend/ and the same /api routes as Vercel.

Run:  python server.py        then open http://localhost:8000
"""
from __future__ import annotations

import json
import sys
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from backend.api_router import ROUTER

FRONTEND = Path(__file__).parent / "frontend"


class DevHandler(SimpleHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path.split("?")[0] == "/api" or self.path.startswith("/api/"):
            status, payload = ROUTER.handle("GET", self.path)
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            super().do_GET()

    def do_POST(self) -> None:
        status, payload = ROUTER.handle("POST", self.path)
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_PUT = do_PATCH = do_DELETE = do_POST


def main(port: int = 8000) -> None:
    server = ThreadingHTTPServer(("", port), partial(DevHandler, directory=str(FRONTEND)))
    print(f"Excel Data Explorer running at http://localhost:{port}  (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 8000)
