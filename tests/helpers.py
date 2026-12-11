"""Shared test helpers: isolated storage + a tiny API client that keeps cookies."""
import tempfile
from pathlib import Path
from urllib.parse import parse_qs

from backend.api_router import ApiRouter, Request
from backend.context import build_context
from backend.excel_reader import ExcelReader
from backend.storage import FileStore

WORKBOOK = Path(__file__).resolve().parent.parent / "data" / "product_dataset.xlsx"
ADMIN_ENV = {"ADMIN_USERNAME": "boss", "ADMIN_PASSWORD": "Str0ng!Pass"}
_SHEET = None


def sheet():
    global _SHEET
    if _SHEET is None:
        _SHEET = ExcelReader(WORKBOOK).read()
    return _SHEET


def new_context(env=None):
    return build_context(FileStore(tempfile.mkdtemp()), sheet(), secret="test-secret", env=env if env is not None else {})


class Client:
    def __init__(self, ctx=None, env=None):
        self.ctx = ctx or new_context(env)
        self.router = ApiRouter(lambda: self.ctx)
        self.cookies = {}

    def request(self, method, url, body=None, headers=None):
        path, _, qs = url.partition("?")
        query = {k: v[0] for k, v in parse_qs(qs, keep_blank_values=True).items()}
        req = Request(method, path, query, body=body, has_body=body is not None, cookies=dict(self.cookies),
                      headers={"content-type": "application/json", "host": "testserver", **(headers or {})})
        resp = self.router.handle(req)
        for name, value in resp.headers:
            if name == "Set-Cookie":
                key, _, rest = value.partition("=")
                val = rest.split(";")[0]
                if val:
                    self.cookies[key] = val
                else:
                    self.cookies.pop(key, None)
        self.last_headers = resp.headers
        return resp.status, resp.payload

    def get(self, url, **kw): return self.request("GET", url, **kw)
    def post(self, url, body=None, **kw): return self.request("POST", url, body or {}, **kw)
    def patch(self, url, body=None, **kw): return self.request("PATCH", url, body or {}, **kw)
    def delete(self, url, **kw): return self.request("DELETE", url, **kw)

    def login(self, username, password):
        return self.post("/api/auth/login", {"username": username, "password": password})


def admin_client():
    """Context with a ready-to-use admin (no forced password change) and a logged-in client."""
    client = Client(env=ADMIN_ENV)
    assert client.login("boss", "Str0ng!Pass")[0] == 200
    return client


def user_client(admin, username, role, password="Passw0rd!x"):
    """Create a user via the admin, complete the forced password change, return their client."""
    status, _ = admin.post("/api/users", {"username": username, "password": "Temp#Pass1", "role": role,
                                          "full_name": username.title()})
    assert status == 201, status
    other = Client(ctx=admin.ctx)
    assert other.login(username, "Temp#Pass1")[0] == 200
    assert other.post("/api/auth/password", {"current_password": "Temp#Pass1", "new_password": password})[0] == 200
    return other
