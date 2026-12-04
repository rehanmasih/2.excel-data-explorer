import json
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from functools import partial

from backend.api_router import ROUTER
from server import FRONTEND, DevHandler


def call(url, method="GET", default=None):
    return ROUTER.handle(method, url, default)


class ApiRouterTests(unittest.TestCase):
    def test_health(self):
        status, body = call("/api/health")
        self.assertEqual((status, body["status"], body["records"]), (200, "ok", 129))

    def test_stats_cards(self):
        status, body = call("/api/stats")
        cards = body["cards"]
        self.assertEqual(status, 200)
        self.assertEqual(cards["total_records"], 129)
        self.assertEqual(cards["total_categories"], 7)
        self.assertEqual(cards["total_products"], 106)
        self.assertEqual(cards["total_founders"], 128)
        self.assertEqual(cards["records_with_phone"], 45)
        self.assertEqual(cards["records_with_email"], 122)  # excludes blank and "No contact details available."

    def test_records_pagination_and_sort(self):
        status, body = call("/api/records?page=2&page_size=10&sort=Category&dir=desc")
        self.assertEqual((status, body["total"], body["page"], len(body["records"])), (200, 129, 2, 10))

    def test_records_filters(self):
        _, body = call("/api/records?category=Marketing&subcategory=Social%20Media")
        self.assertEqual(body["total"], 9)

    def test_search_requires_query(self):
        self.assertEqual(call("/api/search")[0], 400)
        status, body = call("/api/search?q=kagan")
        self.assertEqual(status, 200)
        self.assertGreaterEqual(body["total"], 1)

    def test_record_detail_and_missing(self):
        status, body = call("/api/record?id=2")
        self.assertEqual((status, body["record"]["fields"]["Product_name"]), (200, "WPGraft"))
        self.assertEqual(call("/api/record?id=99999")[0], 404)
        self.assertEqual(call("/api/record")[0], 400)
        self.assertEqual(call("/api/record?id=abc")[0], 400)

    def test_vercel_rewrite_style_route_param(self):
        status, body = call("/api/filters?route=categories", default=None)
        self.assertEqual(status, 200)
        self.assertEqual(len(body["categories"]), 7)

    def test_lists(self):
        self.assertEqual(len(call("/api/products")[1]["products"]), 106)
        self.assertEqual(len(call("/api/founders")[1]["founders"]), 128)
        subs = call("/api/subcategories?category=Operations")[1]["subcategories"]
        self.assertEqual(sum(s["count"] for s in subs), 18)

    def test_invalid_requests(self):
        self.assertEqual(call("/api/records?page=0")[0], 400)
        self.assertEqual(call("/api/records?page_size=5000")[0], 400)
        self.assertEqual(call("/api/records?sort=Bogus")[0], 400)
        self.assertEqual(call("/api/nothing")[0], 404)
        self.assertEqual(call("/api/records", method="POST")[0], 405)


class LiveServerTests(unittest.TestCase):
    """Starts the real dev server and requests it over HTTP."""

    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), partial(DevHandler, directory=str(FRONTEND)))
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def get(self, path):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}") as r:
                return r.status, r.headers.get("Content-Type"), r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers.get("Content-Type"), e.read()

    def test_json_over_http(self):
        status, ctype, raw = self.get("/api/health")
        self.assertEqual(status, 200)
        self.assertIn("application/json", ctype)
        self.assertEqual(json.loads(raw)["records"], 129)

    def test_error_status_over_http(self):
        self.assertEqual(self.get("/api/record?id=99999")[0], 404)


if __name__ == "__main__":
    unittest.main()
