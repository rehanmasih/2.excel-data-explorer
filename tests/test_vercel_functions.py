"""Runs the real api/*.py files through an HTTP server, the way Vercel calls them."""
import importlib.util
import json
import threading
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

API_DIR = Path(__file__).resolve().parent.parent / "api"


def load_handler(name):
    spec = importlib.util.spec_from_file_location(f"api_{name}", API_DIR / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.handler


def request(name, path, method="GET"):
    handler = load_handler(name)
    assert issubclass(handler, BaseHTTPRequestHandler)
    server = HTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{server.server_address[1]}{path}", method=method)
        try:
            with urllib.request.urlopen(req) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())
    finally:
        server.shutdown()


class VercelFunctionTests(unittest.TestCase):
    def test_health(self):
        self.assertEqual(request("health", "/api/health")[1]["records"], 142)

    def test_stats(self):
        self.assertEqual(request("stats", "/api/stats")[1]["cards"]["total_records"], 142)

    def test_records_and_record_rewrite(self):
        self.assertEqual(request("records", "/api/records?page_size=5")[1]["total"], 142)
        status, body = request("records", "/api/records?route=record&id=2")
        self.assertEqual((status, body["record"]["id"]), (200, 2))
        self.assertEqual(request("records", "/api/records?route=record&id=1")[0], 404)

    def test_search(self):
        self.assertGreaterEqual(request("search", "/api/search?q=wpgraft")[1]["total"], 1)
        self.assertEqual(request("search", "/api/search")[0], 400)

    def test_filters_via_rewrite_style_urls(self):
        for route, key, size in [("categories", "categories", 8), ("subcategories", "subcategories", 25),
                                 ("products", "products", 104), ("founders", "founders", 121)]:
            status, body = request("filters", f"/api/filters?route={route}")
            self.assertEqual((status, len(body[key])), (200, size), route)
        # Also works if Vercel passes the original, un-rewritten path.
        self.assertEqual(request("filters", "/api/categories")[0], 200)

    def test_index_and_method_not_allowed(self):
        self.assertIn("endpoints", request("index", "/api")[1])
        self.assertEqual(request("health", "/api/health", method="POST")[0], 405)


if __name__ == "__main__":
    unittest.main()
