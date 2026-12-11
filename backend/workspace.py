"""Layers user edits and comments on top of the (read-only) Excel data."""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import threading
from typing import Any
from urllib.parse import urlparse

from backend.dashboard_service import DashboardService
from backend.data_manager import DataManager, squash
from backend.errors import ConflictError, NotFoundError, PermissionDenied, ValidationError
from backend.excel_reader import SheetData
from backend.search_engine import SearchEngine
from backend.storage import Store
from backend.users import utc_now

MAX_VALUE = 300
MAX_LINK = 2000
MAX_COMMENT = 1000
MAX_COMMENTS_PER_RECORD = 200
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
PHONE_RE = re.compile(r"^[0-9+()\-.\s]{3,32}$")


class Workspace:
    """Excel base records + stored overrides/comments = what users see."""

    EDITS, COUNTS, COMMENTS = "edits", "ccount", "comments"

    def __init__(self, base: SheetData, store: Store) -> None:
        self.base = base
        self.store = store
        self._base_by_id = {r["id"]: r for r in base.records}
        self._lock = threading.Lock()
        self._cached: tuple[str | None, DashboardService | None] = (None, None)

    # ---- reading ----------------------------------------------------------
    def service(self) -> DashboardService:
        edits, counts = self.store.hgetall_many([self.EDITS, self.COUNTS])
        signature = hashlib.sha1(json.dumps([edits, counts], sort_keys=True).encode()).hexdigest()
        with self._lock:
            if self._cached[0] == signature and self._cached[1] is not None:
                return self._cached[1]
        manager = DataManager(SheetData(self.base.source_file, self.base.sheet_name,
                                        self.base.columns, self._merge(edits, counts)))
        service = DashboardService(manager, SearchEngine(manager))
        with self._lock:
            self._cached = (signature, service)
        return service

    def _merge(self, edits: dict[str, Any], counts: dict[str, Any]) -> list[dict[str, Any]]:
        merged = []
        for record in self.base.records:
            fields = dict(record["fields"])
            meta: dict[str, Any] = {"edited": False, "changed": {}, "updated_by": None,
                                    "updated_at": None, "comments": int(counts.get(str(record["id"]), 0))}
            edit = edits.get(str(record["id"]))
            if edit:
                for column, value in edit.get("fields", {}).items():
                    if column in fields:
                        meta["changed"][column] = record["fields"][column]
                        fields[column] = value
                meta.update(edited=bool(meta["changed"]), updated_by=edit.get("updated_by"),
                            updated_at=edit.get("updated_at"))
            merged.append({"id": record["id"], "fields": fields, "meta": meta})
        return merged

    # ---- editing ----------------------------------------------------------
    def edit_record(self, record_id: int, changes: Any, username: str) -> dict[str, Any]:
        base = self._base_by_id.get(record_id)
        if base is None:
            raise NotFoundError(f"Record {record_id} was not found.")
        if not isinstance(changes, dict) or not changes:
            raise ValidationError("No fields to update.")
        service = self.service()
        current = service.manager.get_record(record_id)["fields"]
        role_of = {col: role for role, col in service.manager.roles.items() if col}
        cleaned = {}
        for column, raw in changes.items():
            if column not in base["fields"]:
                raise ValidationError(f"Unknown field: {column}")
            cleaned[column] = self._clean(column, role_of.get(column), raw, current[column])

        stored = self.store.hget(self.EDITS, str(record_id)) or {"fields": {}}
        overrides = dict(stored["fields"])
        changed = False
        for column, value in cleaned.items():
            changed = changed or value != current[column]
            if value == base["fields"][column]:
                overrides.pop(column, None)  # back to the Excel value
            else:
                overrides[column] = value
        if not changed:
            raise ValidationError("No changes to save.")
        if overrides:
            self.store.hset(self.EDITS, str(record_id), {
                "fields": overrides, "updated_by": username, "updated_at": utc_now()})
        else:
            self.store.hdel(self.EDITS, str(record_id))
        return self.service().record_detail(record_id)

    @staticmethod
    def _clean(column: str, role: str | None, raw: Any, current: str | None) -> str | None:
        if raw is None:
            return None
        if isinstance(raw, (int, float)) and not isinstance(raw, bool):
            raw = str(raw)
        if not isinstance(raw, str):
            raise ValidationError(f"{column}: text expected.")
        value = squash(raw) or None
        if value is None:
            return None
        if len(value) > (MAX_LINK if role == "link" else MAX_VALUE):
            raise ValidationError(f"{column} is too long.")
        if value != current:  # only validate what the user actually changed
            if role == "email" and not EMAIL_RE.match(value):
                raise ValidationError(f"{column}: enter a valid email address.")
            if role == "phone" and not (PHONE_RE.match(value) and sum(c.isdigit() for c in value) >= 3):
                raise ValidationError(f"{column}: use digits, spaces, + - ( ) only.")
            if role == "link":
                parsed = urlparse(value)
                if parsed.scheme not in ("http", "https") or not parsed.netloc:
                    raise ValidationError(f"{column}: enter a full link starting with http:// or https://")
        return value

    # ---- comments ---------------------------------------------------------
    def _require_record(self, record_id: int) -> None:
        if record_id not in self._base_by_id:
            raise NotFoundError(f"Record {record_id} was not found.")

    def list_comments(self, record_id: int) -> list[dict[str, Any]]:
        self._require_record(record_id)
        items = self.store.hget(self.COMMENTS, str(record_id)) or []
        return list(reversed(items))  # stored oldest-first, shown newest-first

    def add_comment(self, record_id: int, field: Any, text: Any, user: dict[str, Any]) -> dict[str, Any]:
        self._require_record(record_id)
        if field not in (None, "") and field not in self.base.columns:
            raise ValidationError("Unknown field for comment.")
        text = text.strip() if isinstance(text, str) else ""
        if not text:
            raise ValidationError("Comment cannot be empty.")
        if len(text) > MAX_COMMENT:
            raise ValidationError(f"Comment is too long (max {MAX_COMMENT} characters).")
        items = self.store.hget(self.COMMENTS, str(record_id)) or []
        if len(items) >= MAX_COMMENTS_PER_RECORD:
            raise ConflictError("This record has reached the comment limit.")
        comment = {"id": secrets.token_hex(6), "field": field or None, "text": text,
                   "author": user["username"], "author_name": user.get("full_name") or user["username"],
                   "created_at": utc_now()}
        items.append(comment)
        self.store.hset(self.COMMENTS, str(record_id), items)
        self.store.hset(self.COUNTS, str(record_id), len(items))
        return comment

    def delete_comment(self, record_id: int, comment_id: str, user: dict[str, Any]) -> None:
        self._require_record(record_id)
        items = self.store.hget(self.COMMENTS, str(record_id)) or []
        target = next((c for c in items if c["id"] == comment_id), None)
        if target is None:
            raise NotFoundError("Comment not found.")
        if target["author"] != user["username"] and user["role"] != "admin":
            raise PermissionDenied("You can only delete your own comments.")
        items = [c for c in items if c["id"] != comment_id]
        if items:
            self.store.hset(self.COMMENTS, str(record_id), items)
            self.store.hset(self.COUNTS, str(record_id), len(items))
        else:
            self.store.hdel(self.COMMENTS, str(record_id))
            self.store.hdel(self.COUNTS, str(record_id))
