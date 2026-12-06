"""Exercises app.py the way Vercel's runtime does: a WSGI callable."""
import io
import json
import unittest
from importlib import import_module


def call(path, method="GET"):
    app = import_module("app").app
    path, _, query = path.partition("?")
    captured = {}

    def start_response(status, headers):
        captured["status"] = int(status.split()[0])
        captured["headers"] = dict(headers)

    environ = {"REQUEST_METHOD": method, "PATH_INFO": path, "QUERY_STRING": query,
               "wsgi.input": io.BytesIO(), "SERVER_NAME": "x", "SERVER_PORT": "80"}
    body = b"".join(app(environ, start_response))
    return captured["status"], captured["headers"], body


class WsgiAppTests(unittest.TestCase):
    def test_top_level_names_vercel_looks_for(self):
        module = import_module("app")
        self.assertTrue(callable(module.app))
        self.assertTrue(callable(module.application))

    def test_api_health(self):
        status, headers, body = call("/api/health")
        self.assertEqual(status, 200)
        self.assertIn("application/json", headers["Content-Type"])
        self.assertEqual(json.loads(body)["status"], "ok")

    def test_every_api_endpoint(self):
        for path in ("/api", "/api/stats", "/api/records?page_size=5", "/api/record?id=2",
                     "/api/search?q=wpgraft", "/api/categories", "/api/subcategories",
                     "/api/products", "/api/founders"):
            self.assertEqual(call(path)[0], 200, path)

    def test_api_errors(self):
        self.assertEqual(call("/api/record?id=99999")[0], 404)
        self.assertEqual(call("/api/search")[0], 400)
        self.assertEqual(call("/api/nope")[0], 404)
        self.assertEqual(call("/api/health", "POST")[0], 405)

    def test_static_files_and_types(self):
        status, headers, body = call("/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", headers["Content-Type"])
        self.assertIn(b"Excel Data Explorer", body)
        for name, ctype in (("app.js", "javascript"), ("api.js", "javascript"),
                            ("components.js", "javascript"), ("styles.css", "text/css")):
            s, h, _ = call(f"/{name}")
            self.assertEqual(s, 200, name)
            self.assertIn(ctype, h["Content-Type"], name)

    def test_api_js_is_static_not_api(self):
        self.assertIn("javascript", call("/api.js")[1]["Content-Type"])

    def test_path_traversal_blocked(self):
        for path in ("/../app.py", "/../data/product_dataset.xlsx", "/..%2fapp.py", "/data/product_dataset.xlsx"):
            self.assertEqual(call(path)[0], 404, path)

    def test_head_has_no_body(self):
        status, _, body = call("/api/health", "HEAD")
        self.assertEqual((status, body), (200, b""))


if __name__ == "__main__":
    unittest.main()
