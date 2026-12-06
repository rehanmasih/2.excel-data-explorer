"""Single WSGI entrypoint for Vercel (and local use).

Vercel's Python runtime looks for a top-level ``app`` callable. It serves:
  /api/...   the JSON API (see backend/api_router.py)
  everything else   the static dashboard from web/
No third-party framework is used: this is plain WSGI from the standard library.
"""
from __future__ import annotations

import json
import mimetypes
import sys
from http import HTTPStatus
from pathlib import Path
from typing import Callable, Iterable

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.api_router import ROUTER  # noqa: E402

PUBLIC = ROOT / "web"
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")

StartResponse = Callable[..., Callable[[bytes], object]]


def _respond(start_response: StartResponse, status: int, headers: list[tuple[str, str]],
             body: bytes, method: str) -> Iterable[bytes]:
    line = f"{status} {HTTPStatus(status).phrase}"
    start_response(line, headers + [("Content-Length", str(len(body)))])
    return [b""] if method == "HEAD" else [body]


def _api(environ: dict, start_response: StartResponse, method: str) -> Iterable[bytes]:
    query = environ.get("QUERY_STRING", "")
    path = environ.get("PATH_INFO", "")
    status, payload = ROUTER.handle(method, path + (f"?{query}" if query else ""))
    headers = [("Content-Type", "application/json; charset=utf-8")]
    if status == 200:
        headers.append(("Cache-Control", "public, max-age=60, s-maxage=3600"))
    if status == 405:
        headers.append(("Allow", "GET, HEAD"))
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    return _respond(start_response, status, headers, body, method)


def _static(path: str, start_response: StartResponse, method: str) -> Iterable[bytes]:
    if method not in ("GET", "HEAD"):
        return _respond(start_response, 405, [("Allow", "GET, HEAD"),
                        ("Content-Type", "text/plain; charset=utf-8")], b"Method not allowed", method)
    target = (PUBLIC / (path.lstrip("/") or "index.html")).resolve()
    if target.is_dir():
        target = target / "index.html"
    if PUBLIC.resolve() not in target.parents or not target.is_file():  # blocks ../ tricks
        return _respond(start_response, 404, [("Content-Type", "text/plain; charset=utf-8")],
                        b"Not found", method)
    ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
    if ctype.startswith("text/") or ctype in ("application/json", "text/javascript"):
        ctype += "; charset=utf-8"
    return _respond(start_response, 200,
                    [("Content-Type", ctype), ("Cache-Control", "public, max-age=300")],
                    target.read_bytes(), method)


def app(environ: dict, start_response: StartResponse) -> Iterable[bytes]:
    method = environ.get("REQUEST_METHOD", "GET").upper()
    path = environ.get("PATH_INFO", "/") or "/"
    if path == "/api" or path.startswith("/api/"):
        return _api(environ, start_response, method)
    return _static(path, start_response, method)


application = app  # alias some hosts look for
