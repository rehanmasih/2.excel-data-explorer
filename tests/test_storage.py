import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from backend.errors import StorageError
from backend.storage import FileStore, RedisStore, create_store


class FakeUpstash(BaseHTTPRequestHandler):
    """Minimal imitation of the Upstash REST API (only the commands the app uses)."""
    data = {}
    token = "tok"

    def log_message(self, *a): pass

    def _run(self, cmd):
        op, args = cmd[0].upper(), cmd[1:]
        h = self.data
        if op == "HSET": h.setdefault(args[0], {})[args[1]] = args[2]; return 1
        if op == "HGET": return h.get(args[0], {}).get(args[1])
        if op == "HDEL": return 1 if h.get(args[0], {}).pop(args[1], None) is not None else 0
        if op == "HGETALL": return [x for kv in h.get(args[0], {}).items() for x in kv]
        if op == "GET": return h.get("v:" + args[0])
        if op == "SET":
            if "NX" in args and "v:" + args[0] in h: return None
            h["v:" + args[0]] = args[1]; return "OK"
        raise ValueError(op)

    def do_POST(self):
        if self.headers.get("Authorization") != f"Bearer {self.token}":
            self.send_response(401); self.end_headers(); self.wfile.write(b'{"error":"bad token"}'); return
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        out = [{"result": self._run(c)} for c in body] if self.path == "/pipeline" else {"result": self._run(body)}
        raw = json.dumps(out).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw)


class StoreContract:
    def test_hash_roundtrip(self):
        s = self.store
        self.assertIsNone(s.hget("h", "a"))
        s.hset("h", "a", {"x": [1, "é"]})
        s.hset("h", "b", 2)
        self.assertEqual(s.hget("h", "a"), {"x": [1, "é"]})
        self.assertEqual(s.hgetall("h"), {"a": {"x": [1, "é"]}, "b": 2})
        s.hdel("h", "a")
        self.assertIsNone(s.hget("h", "a"))
        self.assertEqual(s.hgetall("nothing"), {})

    def test_many_and_set_if_absent(self):
        s = self.store
        s.hset("one", "k", 1)
        self.assertEqual(s.hgetall_many(["one", "two"]), [{"k": 1}, {}])
        self.assertTrue(s.set_if_absent("secret", "first"))
        self.assertFalse(s.set_if_absent("secret", "second"))
        self.assertEqual(s.get("secret"), "first")


class FileStoreTests(StoreContract, unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.store = FileStore(self.dir)

    def test_persists_between_instances(self):
        self.store.hset("h", "k", "v")
        self.assertEqual(FileStore(self.dir).hget("h", "k"), "v")

    def test_corrupt_file_raises_storage_error(self):
        (self.store._path).write_text("{not json")
        with self.assertRaises(StorageError):
            self.store.hget("h", "k")


class RedisStoreTests(StoreContract, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), FakeUpstash)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.server.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown(); cls.server.server_close()

    def setUp(self):
        FakeUpstash.data = {}
        self.store = RedisStore(self.url, "tok")

    def test_bad_token_is_storage_error(self):
        with self.assertRaises(StorageError):
            RedisStore(self.url, "wrong").hget("h", "k")

    def test_unreachable_is_storage_error(self):
        with self.assertRaises(StorageError):
            RedisStore("http://127.0.0.1:9", "tok", timeout=1).hget("h", "k")


class FactoryTests(unittest.TestCase):
    def test_redis_chosen_when_vercel_kv_vars_present(self):
        s = create_store({"KV_REST_API_URL": "https://x", "KV_REST_API_TOKEN": "t"})
        self.assertEqual((s.kind, s.persistent), ("redis", True))
        s = create_store({"UPSTASH_REDIS_REST_URL": "https://x", "UPSTASH_REDIS_REST_TOKEN": "t"})
        self.assertEqual(s.kind, "redis")

    def test_file_store_temporary_on_vercel_without_redis(self):
        s = create_store({"VERCEL": "1"})
        self.assertEqual((s.kind, s.persistent), ("file", False))

    def test_file_store_local_is_persistent(self):
        s = create_store({"STORE_DIR": tempfile.mkdtemp()})
        self.assertEqual((s.kind, s.persistent), ("file", True))


if __name__ == "__main__":
    unittest.main()
