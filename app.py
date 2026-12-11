"""Single WSGI entrypoint for Vercel (and local use).

Vercel's Python runtime looks for a top-level ``app`` callable. It serves:
  /api/...          the JSON API (see backend/api_router.py)
  everything else   the static dashboard from web/
No third-party framework is used: this is plain WSGI from the standard library.
"""
from __future__ import annotations

import json
import mimetypes
import sys
from http import HTTPStatus
from http.cookies import SimpleCookie
from pathlib import Path
from typing import Callable, Iterable
from urllib.parse import parse_qs

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.api_router import ROUTER, Request  # noqa: E402

PUBLIC = ROOT / "web"
MAX_BODY = 64 * 1024
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")

StartResponse = Callable[..., Callable[[bytes], object]]


def _respond(start_response: StartResponse, status: int, headers: list[tuple[str, str]],
             body: bytes, method: str) -> Iterable[bytes]:
    start_response(f"{status} {HTTPStatus(status).phrase}", headers + [("Content-Length", str(len(body)))])
    return [b""] if method == "HEAD" else [body]


def build_request(environ: dict) -> Request:
    headers = {k[5:].replace("_", "-").lower(): v for k, v in environ.items() if k.startswith("HTTP_")}
    for wsgi_key, name in (("CONTENT_TYPE", "content-type"), ("CONTENT_LENGTH", "content-length")):
        if environ.get(wsgi_key):
            headers[name] = environ[wsgi_key]
    try:
        length = int(environ.get("CONTENT_LENGTH") or 0)
    except ValueError:
        length = 0
    body, bad_json = None, False
    if length > 0:
        raw = environ["wsgi.input"].read(min(length, MAX_BODY + 1))
        try:
            parsed = json.loads(raw) if len(raw) <= MAX_BODY else None
            body = parsed if isinstance(parsed, dict) else None
            bad_json = body is None
        except ValueError:
            bad_json = True
    cookies = {k: m.value for k, m in SimpleCookie(headers.get("cookie", "")).items()}
    query = {k: v[0] for k, v in parse_qs(environ.get("QUERY_STRING", ""), keep_blank_values=True).items()}
    proto = headers.get("x-forwarded-proto", environ.get("wsgi.url_scheme", "http")).split(",")[0].strip()
    return Request(
        method=environ.get("REQUEST_METHOD", "GET").upper(), path=environ.get("PATH_INFO", "/") or "/",
        query=query, body=body, has_body=length > 0, bad_json=bad_json,
        cookies=cookies, headers=headers, secure=proto == "https",
    )


def _api(environ: dict, start_response: StartResponse) -> Iterable[bytes]:
    request = build_request(environ)
    response = ROUTER.handle(request)
    payload = json.dumps(response.payload, ensure_ascii=False).encode("utf-8")
    headers = [("Content-Type", "application/json; charset=utf-8")] + response.headers
    if response.status == 405:
        headers.append(("Allow", "GET, HEAD, POST, PATCH, PUT, DELETE"))
    return _respond(start_response, response.status, headers, payload, request.method)


def _static(path: str, start_response: StartResponse, method: str) -> Iterable[bytes]:
    if method not in ("GET", "HEAD"):
        return _respond(start_response, 405, [("Allow", "GET, HEAD"),
                        ("Content-Type", "text/plain; charset=utf-8")], b"Method not allowed", method)
    target = (PUBLIC / (path.lstrip("/") or "index.html")).resolve()
    if target.is_dir():
        target = target / "index.html"
    if PUBLIC.resolve() not in target.parents or not target.is_file():  # blocks ../ tricks
        return _respond(start_response, 404, [("Content-Type", "text/plain; charset=utf-8")], b"Not found", method)
    ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
    if ctype.startswith("text/") or ctype in ("application/json", "text/javascript"):
        ctype += "; charset=utf-8"
    return _respond(start_response, 200, [("Content-Type", ctype), ("Cache-Control", "no-cache")],
                    target.read_bytes(), method)


def app(environ: dict, start_response: StartResponse) -> Iterable[bytes]:
    method = environ.get("REQUEST_METHOD", "GET").upper()
    path = environ.get("PATH_INFO", "/") or "/"
    if path == "/api" or path.startswith("/api/"):
        return _api(environ, start_response)
    return _static(path, start_response, method)


application = app  # alias some hosts look for
