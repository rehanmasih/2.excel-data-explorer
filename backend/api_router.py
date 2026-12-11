"""HTTP-style request -> response for the whole JSON API (sessions, permissions, records)."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Callable
from urllib.parse import urlparse

from backend.context import Context, get_context
from backend.errors import (AppError, AuthError, PasswordChangeRequired, PermissionDenied,
                            ValidationError)
from backend.excel_reader import ExcelReadError
from backend.security import fingerprint
from backend.users import PERMISSIONS, ROLE_DESCRIPTIONS, public_user

log = logging.getLogger("xde")
COOKIE = "session"
SESSION_SECONDS = 8 * 3600
WRITE_METHODS = ("POST", "PUT", "PATCH", "DELETE")
OPEN_WHEN_PASSWORD_CHANGE_PENDING = ("auth/me", "auth/password", "auth/logout")
ENDPOINTS = (
    "health", "auth/login", "auth/logout", "auth/me", "auth/password", "stats", "records",
    "record", "search", "categories", "subcategories", "products", "founders", "comments", "users",
)


@dataclass
class Request:
    method: str
    path: str
    query: dict[str, str] = field(default_factory=dict)
    body: dict[str, Any] | None = None
    has_body: bool = False
    bad_json: bool = False
    cookies: dict[str, str] = field(default_factory=dict)
    headers: dict[str, str] = field(default_factory=dict)  # lower-case names
    secure: bool = False


@dataclass
class Response:
    status: int
    payload: dict[str, Any]
    headers: list[tuple[str, str]] = field(default_factory=list)


def _int(params: dict[str, str], name: str, default: int | None) -> int:
    raw = params.get(name)
    if raw in (None, ""):
        if default is None:
            raise ValidationError(f"Missing required parameter: {name}")
        return default
    try:
        return int(raw)
    except ValueError:
        raise ValidationError(f"Parameter '{name}' must be a whole number.") from None


class ApiRouter:
    def __init__(self, context_factory: Callable[[], Context] = get_context) -> None:
        self._context_factory = context_factory

    # ---- entry point -------------------------------------------------------
    def handle(self, req: Request) -> Response:
        try:
            response = self._handle(req)
        except AppError as exc:
            response = Response(exc.status, {"error": str(exc), "code": exc.code})
        except ExcelReadError as exc:
            response = Response(500, {"error": f"Data source problem: {exc}", "code": "data_error"})
        except Exception:  # never leak internals
            log.exception("Unhandled API error")
            response = Response(500, {"error": "Unexpected server error.", "code": "server_error"})
        response.headers.append(("Cache-Control", "no-store"))  # data is private
        return response

    def _handle(self, req: Request) -> Response:
        method = "GET" if req.method == "HEAD" else req.method
        route = req.path[len("/api"):].strip("/")
        if method not in ("GET",) + WRITE_METHODS:
            raise _MethodNotAllowed()
        if method in WRITE_METHODS:
            self._check_origin(req)
            if req.has_body and "application/json" not in req.headers.get("content-type", ""):
                raise ValidationError("Send JSON with Content-Type: application/json.")
            if req.bad_json:
                raise ValidationError("Request body is not valid JSON.")
        public_methods = {"": "GET", "health": "GET", "auth/login": "POST", "auth/logout": "POST"}
        if route in public_methods and method != public_methods[route]:
            raise _MethodNotAllowed()
        if method == "GET" and route == "":
            return Response(200, {"name": "Excel Data Explorer API", "endpoints": [f"/api/{e}" for e in ENDPOINTS]})
        if method == "GET" and route == "health":
            return self._health()
        ctx = self._context_factory()
        if method == "POST" and route == "auth/login":
            return self._login(ctx, req)
        if method == "POST" and route == "auth/logout":
            return Response(200, {"ok": True}, [("Set-Cookie", self._cookie("", 0, req.secure))])

        user = self._session_user(ctx, req)
        if user is None:
            raise AuthError("Please sign in to continue.")
        if user.get("must_change_password") and route not in OPEN_WHEN_PASSWORD_CHANGE_PENDING:
            raise PasswordChangeRequired("You must change your password before continuing.")
        return self._authenticated(ctx, req, method, route, user)

    # ---- authenticated routes ----------------------------------------------
    def _authenticated(self, ctx: Context, req: Request, method: str, route: str,
                       user: dict[str, Any]) -> Response:
        q, body = req.query, req.body or {}
        perms = PERMISSIONS.get(user["role"], frozenset())

        def need(permission: str) -> None:
            if permission not in perms:
                raise PermissionDenied("You do not have permission to do this.")

        if route == "auth/me" and method == "GET":
            return Response(200, self._session_payload(ctx, user))
        if route == "auth/password" and method == "POST":
            updated = ctx.users.change_password(user["username"], body.get("current_password"), body.get("new_password"))
            cookie = self._cookie(self._token(ctx, updated), SESSION_SECONDS, req.secure)
            return Response(200, self._session_payload(ctx, updated), [("Set-Cookie", cookie)])

        if method == "GET" and route in ("stats", "records", "record", "search", "categories",
                                         "subcategories", "products", "founders"):
            need("view")
            return Response(200, self._read(ctx, route, q))

        if route == "record" and method in ("PATCH", "PUT"):
            need("edit")
            return Response(200, ctx.workspace.edit_record(_int(q, "id", None), body.get("fields"), user["username"]))

        if route == "comments":
            need("view")
            if method == "GET":
                return Response(200, {"comments": ctx.workspace.list_comments(_int(q, "record_id", None))})
            need("comment")
            if method == "POST":
                comment = ctx.workspace.add_comment(_int(body, "record_id", None), body.get("field"), body.get("text"), user)
                return Response(201, {"comment": comment})
            if method == "DELETE":
                ctx.workspace.delete_comment(_int(q, "record_id", None), q.get("id", ""), user)
                return Response(200, {"ok": True})

        if route == "users":
            need("manage_users")
            if method == "GET":
                return Response(200, {"users": ctx.users.list(), "roles": ROLE_DESCRIPTIONS})
            if method == "POST":
                created = ctx.users.create(user["username"], body.get("username"), body.get("password"),
                                           body.get("role"), body.get("full_name"))
                return Response(201, {"user": created})
            if method == "PATCH":
                updated = ctx.users.update(user["username"], q.get("username", ""), role=body.get("role"),
                                           active=body.get("active"), full_name=body.get("full_name"),
                                           password=body.get("password"))
                return Response(200, {"user": updated})

        if route in ENDPOINTS:
            raise _MethodNotAllowed()
        return Response(404, {"error": f"Unknown endpoint: /api/{route}", "code": "not_found"})

    def _read(self, ctx: Context, route: str, p: dict[str, str]) -> dict[str, Any]:
        service = ctx.workspace.service()
        if route == "stats":
            return service.stats()
        if route == "categories":
            return service.categories()
        if route == "subcategories":
            return service.subcategories(p.get("category"))
        if route == "products":
            return service.products()
        if route == "founders":
            return service.founders()
        if route == "record":
            return service.record_detail(_int(p, "id", None))
        if route == "search" and not p.get("q", "").strip():
            raise ValidationError("Missing search text: use ?q=...")
        return service.records_page(
            query=p.get("q", ""), category=p.get("category"), subcategory=p.get("subcategory"),
            product=p.get("product"), founder=p.get("founder"), sort_by=p.get("sort") or None,
            descending=p.get("dir", "asc").lower() == "desc",
            page=_int(p, "page", 1), page_size=_int(p, "page_size", 25),
        )

    # ---- sessions -----------------------------------------------------------
    def _health(self) -> Response:
        ctx = self._context_factory()
        return Response(200, {"status": "ok", "records": len(ctx.workspace.base.records),
                              "storage": {"kind": ctx.store.kind, "persistent": ctx.store.persistent}})

    def _login(self, ctx: Context, req: Request) -> Response:
        body = req.body or {}
        user = ctx.users.authenticate(body.get("username"), body.get("password"))
        cookie = self._cookie(self._token(ctx, user), SESSION_SECONDS, req.secure)
        return Response(200, self._session_payload(ctx, user), [("Set-Cookie", cookie)])

    @staticmethod
    def _token(ctx: Context, user: dict[str, Any]) -> str:
        return ctx.signer.sign({"u": user["username"], "pw": fingerprint(user["password_hash"])}, SESSION_SECONDS)

    @staticmethod
    def _session_payload(ctx: Context, user: dict[str, Any]) -> dict[str, Any]:
        return {"user": public_user(user), "roles": ROLE_DESCRIPTIONS,
                "storage": {"kind": ctx.store.kind, "persistent": ctx.store.persistent}}

    @staticmethod
    def _session_user(ctx: Context, req: Request) -> dict[str, Any] | None:
        token = req.cookies.get(COOKIE)
        data = ctx.signer.verify(token) if token else None
        if not data:
            return None
        user = ctx.users.get(data.get("u", ""))
        if not user or not user.get("active", True) or data.get("pw") != fingerprint(user["password_hash"]):
            return None
        return user

    @staticmethod
    def _cookie(value: str, max_age: int, secure: bool) -> str:
        parts = [f"{COOKIE}={value}", "Path=/", "HttpOnly", "SameSite=Lax", f"Max-Age={max_age}"]
        if secure:
            parts.append("Secure")
        return "; ".join(parts)

    @staticmethod
    def _check_origin(req: Request) -> None:
        origin = req.headers.get("origin")
        if not origin:
            return
        host = (req.headers.get("x-forwarded-host") or req.headers.get("host") or "").split(",")[0].strip().lower()
        if urlparse(origin).netloc.lower() != host:
            raise PermissionDenied("Cross-site request blocked.")


class _MethodNotAllowed(AppError):
    status, code = 405, "method_not_allowed"

    def __init__(self) -> None:
        super().__init__("Method not allowed for this endpoint.")


ROUTER = ApiRouter()
