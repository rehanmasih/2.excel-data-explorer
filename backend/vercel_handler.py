"""Builds a Vercel-compatible ``handler`` class for an API route."""
from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler

from backend.api_router import ROUTER


def make_handler(default_route: str | None = None) -> type[BaseHTTPRequestHandler]:
    class handler(BaseHTTPRequestHandler):
        def _respond(self, method: str) -> None:
            status, payload = ROUTER.handle(method, self.path, default_route)
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            if status == 200:
                self.send_header("Cache-Control", "public, max-age=60, s-maxage=3600")
            if status == 405:
                self.send_header("Allow", "GET, HEAD")
            self.end_headers()
            if method != "HEAD":
                self.wfile.write(body)

        def do_GET(self) -> None:
            self._respond("GET")

        def do_HEAD(self) -> None:
            self._respond("HEAD")

        def do_POST(self) -> None:
            self._respond("POST")

        do_PUT = do_PATCH = do_DELETE = do_POST

    return handler
