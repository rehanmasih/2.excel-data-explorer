"""Small key/hash storage for users, edits and comments.

The Excel workbook is never written to. Everything users change is stored here:

* RedisStore - Upstash/Vercel Redis over its REST API (permanent; recommended on Vercel).
* FileStore  - a JSON file. Permanent on your own computer; on Vercel it lives in
               /tmp and is temporary (lost on cold starts / redeploys).

Both expose the same methods; values are any JSON-serialisable object.
"""
from __future__ import annotations

import json
import os
import tempfile
import threading
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from backend.errors import StorageError

ROOT = Path(__file__).resolve().parent.parent


class Store:
    kind = "abstract"
    persistent = False

    def hget(self, name: str, key: str) -> Any | None: raise NotImplementedError
    def hset(self, name: str, key: str, value: Any) -> None: raise NotImplementedError
    def hdel(self, name: str, key: str) -> None: raise NotImplementedError
    def hgetall(self, name: str) -> dict[str, Any]: raise NotImplementedError
    def get(self, key: str) -> Any | None: raise NotImplementedError
    def set_if_absent(self, key: str, value: Any) -> bool: raise NotImplementedError

    def hgetall_many(self, names: list[str]) -> list[dict[str, Any]]:
        return [self.hgetall(n) for n in names]


class FileStore(Store):
    kind = "file"

    def __init__(self, directory: str | Path, persistent: bool = True) -> None:
        self.persistent = persistent
        self._lock = threading.RLock()
        try:
            Path(directory).mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise StorageError(f"Cannot create storage folder: {exc}") from exc
        self._path = Path(directory) / "store.json"

    def _load(self) -> dict[str, Any]:
        try:
            return json.loads(self._path.read_text("utf-8"))
        except FileNotFoundError:
            return {"hashes": {}, "values": {}}
        except (OSError, ValueError) as exc:
            raise StorageError(f"Storage file unreadable: {exc}") from exc

    def _save(self, data: dict[str, Any]) -> None:
        try:
            tmp = self._path.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False), "utf-8")
            os.replace(tmp, self._path)
        except OSError as exc:
            raise StorageError(f"Cannot write storage: {exc}") from exc

    def hget(self, name: str, key: str) -> Any | None:
        with self._lock:
            return self._load()["hashes"].get(name, {}).get(key)

    def hset(self, name: str, key: str, value: Any) -> None:
        with self._lock:
            data = self._load()
            data["hashes"].setdefault(name, {})[key] = value
            self._save(data)

    def hdel(self, name: str, key: str) -> None:
        with self._lock:
            data = self._load()
            if data["hashes"].get(name, {}).pop(key, None) is not None:
                self._save(data)

    def hgetall(self, name: str) -> dict[str, Any]:
        with self._lock:
            return dict(self._load()["hashes"].get(name, {}))

    def hgetall_many(self, names: list[str]) -> list[dict[str, Any]]:
        with self._lock:
            hashes = self._load()["hashes"]
            return [dict(hashes.get(n, {})) for n in names]

    def get(self, key: str) -> Any | None:
        with self._lock:
            return self._load()["values"].get(key)

    def set_if_absent(self, key: str, value: Any) -> bool:
        with self._lock:
            data = self._load()
            if key in data["values"]:
                return False
            data["values"][key] = value
            self._save(data)
            return True


class RedisStore(Store):
    """Upstash Redis REST API using only urllib (no extra packages)."""

    kind = "redis"
    persistent = True

    def __init__(self, url: str, token: str, prefix: str = "xde:", timeout: float = 8.0) -> None:
        self._url = url.rstrip("/")
        self._token = token
        self._prefix = prefix
        self._timeout = timeout

    def _post(self, path: str, payload: Any) -> Any:
        request = urllib.request.Request(
            self._url + path,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Authorization": f"Bearer {self._token}", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:
                return json.loads(response.read())
        except (urllib.error.URLError, OSError, ValueError) as exc:
            raise StorageError("Could not reach the Redis storage service.") from exc

    def _command(self, *args: Any) -> Any:
        body = self._post("", list(args))
        if isinstance(body, dict) and body.get("error"):
            raise StorageError(f"Storage error: {body['error']}")
        return body.get("result") if isinstance(body, dict) else None

    def _pipeline(self, commands: list[list[Any]]) -> list[Any]:
        body = self._post("/pipeline", commands)
        if not isinstance(body, list) or len(body) != len(commands):
            raise StorageError("Unexpected reply from the storage service.")
        out = []
        for item in body:
            if item.get("error"):
                raise StorageError(f"Storage error: {item['error']}")
            out.append(item.get("result"))
        return out

    @staticmethod
    def _decode(raw: Any) -> Any | None:
        return None if raw is None else json.loads(raw)

    @staticmethod
    def _pairs(flat: Any) -> dict[str, Any]:
        flat = flat or []
        if isinstance(flat, dict):
            return {k: json.loads(v) for k, v in flat.items()}
        return {flat[i]: json.loads(flat[i + 1]) for i in range(0, len(flat) - 1, 2)}

    def hget(self, name: str, key: str) -> Any | None:
        return self._decode(self._command("HGET", self._prefix + name, key))

    def hset(self, name: str, key: str, value: Any) -> None:
        self._command("HSET", self._prefix + name, key, json.dumps(value, ensure_ascii=False))

    def hdel(self, name: str, key: str) -> None:
        self._command("HDEL", self._prefix + name, key)

    def hgetall(self, name: str) -> dict[str, Any]:
        return self._pairs(self._command("HGETALL", self._prefix + name))

    def hgetall_many(self, names: list[str]) -> list[dict[str, Any]]:
        results = self._pipeline([["HGETALL", self._prefix + n] for n in names])
        return [self._pairs(r) for r in results]

    def get(self, key: str) -> Any | None:
        return self._decode(self._command("GET", self._prefix + key))

    def set_if_absent(self, key: str, value: Any) -> bool:
        return self._command("SET", self._prefix + key, json.dumps(value), "NX") == "OK"


def create_store(env: dict[str, str] | None = None) -> Store:
    """Pick the best available storage from environment variables."""
    env = os.environ if env is None else env
    url = env.get("KV_REST_API_URL") or env.get("UPSTASH_REDIS_REST_URL")
    token = env.get("KV_REST_API_TOKEN") or env.get("UPSTASH_REDIS_REST_TOKEN")
    if url and token:
        return RedisStore(url, token)
    on_vercel = bool(env.get("VERCEL"))
    if env.get("STORE_DIR"):
        directory: Path | str = env["STORE_DIR"]
    elif on_vercel:
        directory = Path(tempfile.gettempdir()) / "excel-data-explorer"
    else:
        directory = ROOT / "storage"
    try:
        return FileStore(directory, persistent=not on_vercel)
    except StorageError:  # read-only project folder: fall back to the temp folder
        return FileStore(Path(tempfile.gettempdir()) / "excel-data-explorer", persistent=False)
