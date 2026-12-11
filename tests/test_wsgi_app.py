"""Exercises app.py the way Vercel's runtime does: a WSGI callable (with real cookies/JSON)."""
import io
import json
import os
import shutil
import tempfile
import unittest

_STORE = tempfile.mkdtemp()
_ENV = {"STORE_DIR": _STORE, "ADMIN_USERNAME": "boss", "ADMIN_PASSWORD": "Str0ng!Pass", "SECRET_KEY": "wsgi-test-secret"}
_OLD = {k: os.environ.get(k) for k in _ENV}


def setUpModule():
    os.environ.update(_ENV)
    from backend.context import get_context
    get_context.cache_clear()


def tearDownModule():
    for k, v in _OLD.items():
        os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
    from backend.context import get_context
    get_context.cache_clear()
    shutil.rmtree(_STORE, ignore_errors=True)


def call(path, method="GET", body=None, cookie=None, headers=None):
    from importlib import import_module
    app = import_module("app").app
    path, _, query = path.partition("?")
    raw = json.dumps(body).encode() if body is not None else b""
    captured = {}

    def start_response(status, hdrs):
        captured["status"] = int(status.split()[0])
        captured["headers"] = hdrs

    environ = {"REQUEST_METHOD": method, "PATH_INFO": path, "QUERY_STRING": query, "wsgi.input": io.BytesIO(raw),
               "CONTENT_LENGTH": str(len(raw)), "CONTENT_TYPE": "application/json", "SERVER_NAME": "x",
               "SERVER_PORT": "80", "wsgi.url_scheme": "http", "HTTP_HOST": "testserver"}
    if cookie:
        environ["HTTP_COOKIE"] = cookie
    for k, v in (headers or {}).items():
        environ["HTTP_" + k.upper().replace("-", "_")] = v
    out = b"".join(app(environ, start_response))
    return captured["status"], dict(captured["headers"]), out


def login():
    status, headers, _ = call("/api/auth/login", "POST", {"username": "boss", "password": "Str0ng!Pass"})
    assert status == 200, status
    return headers["Set-Cookie"].split(";")[0]


class WsgiAppTests(unittest.TestCase):
    def test_top_level_names_vercel_looks_for(self):
        from importlib import import_module
        module = import_module("app")
        self.assertTrue(callable(module.app) and callable(module.application))

    def test_health_public_and_no_store(self):
        status, headers, body = call("/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertEqual(json.loads(body)["status"], "ok")

    def test_api_requires_login_then_works_with_cookie(self):
        self.assertEqual(call("/api/records")[0], 401)
        cookie = login()
        status, headers, body = call("/api/records?page_size=5", cookie=cookie)
        self.assertEqual((status, json.loads(body)["total"]), (200, 129))
        self.assertEqual(headers["Cache-Control"], "no-store")  # private data is never cached

    def test_edit_and_comment_over_wsgi(self):
        cookie = login()
        status, _, body = call("/api/record?id=2", "PATCH", {"fields": {"Stage": "Contacted"}}, cookie)
        self.assertEqual((status, json.loads(body)["record"]["fields"]["Stage"]), (200, "Contacted"))
        status, _, _ = call("/api/comments", "POST", {"record_id": 2, "field": "Stage", "text": "hello"}, cookie)
        self.assertEqual(status, 201)
        _, _, body = call("/api/comments?record_id=2", cookie=cookie)
        self.assertEqual(json.loads(body)["comments"][0]["text"], "hello")

    def test_bad_json_and_errors(self):
        cookie = login()
        environ_status = call("/api/comments", "POST", None, cookie)[0]
        self.assertEqual(environ_status, 400)
        self.assertEqual(call("/api/nope", cookie=cookie)[0], 404)
        self.assertEqual(call("/api/health", "POST", {})[0], 405)

    def test_static_files_and_types(self):
        status, headers, body = call("/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", headers["Content-Type"])
        self.assertIn(b"Excel Data Explorer", body)
        for name, ctype in (("app.js", "javascript"), ("api.js", "javascript"), ("components.js", "javascript"),
                            ("auth.js", "javascript"), ("styles.css", "text/css")):
            s, h, _ = call(f"/{name}")
            self.assertEqual(s, 200, name)
            self.assertIn(ctype, h["Content-Type"], name)

    def test_static_cannot_leak_files(self):
        for path in ("/../app.py", "/../data/product_dataset.xlsx", "/..%2fapp.py", "/data/product_dataset.xlsx",
                     "/storage/store.json", "/../storage/store.json"):
            self.assertEqual(call(path)[0], 404, path)

    def test_head_has_no_body(self):
        status, _, body = call("/api/health", "HEAD")
        self.assertEqual((status, body), (200, b""))


if __name__ == "__main__":
    unittest.main()
