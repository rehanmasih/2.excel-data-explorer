"""In-memory storage of records plus lists of unique categories, products, etc."""
from __future__ import annotations

import re
from collections import Counter
from typing import Any

from backend.excel_reader import Record, SheetData

# Which semantic "role" each column plays, matched on a simplified header name.
ROLE_ALIASES: dict[str, tuple[str, ...]] = {
    "category": ("category",),
    "subcategory": ("subcategory", "subcat"),
    "product": ("productname", "product"),
    "founder": ("foundername", "founder"),
    "email": ("email", "emailaddress"),
    "phone": ("phoneno", "phone", "phonenumber", "mobile"),
    "link": ("link", "url", "profilelink"),
    "stage": ("stage",),
}


def squash(text: str) -> str:
    """Collapse runs of whitespace and trim."""
    return " ".join(text.split())


def normalize(text: str | None) -> str:
    """Grouping key: trimmed, single-spaced, case-insensitive."""
    return squash(text).casefold() if text else ""


def header_key(header: str) -> str:
    return re.sub(r"[^a-z0-9]", "", header.lower())


class DataManager:
    """Holds the records and answers 'what exists?' questions.

    Original values are never altered. Grouping (for category lists and so on)
    only ignores letter case and extra spaces, so ``'Marketing '`` and
    ``'Marketing'`` are counted together. Different spellings stay separate.
    """

    def __init__(self, sheet: SheetData) -> None:
        self.source_file = sheet.source_file
        self.sheet_name = sheet.sheet_name
        self.columns = sheet.columns
        self._records = sheet.records
        self._by_id = {r["id"]: r for r in self._records}
        self.roles: dict[str, str | None] = self._detect_roles()
        self._keys = {
            r["id"]: {role: normalize(self.value(r, role)) for role in self.roles}
            for r in self._records
        }
        self._labels = self._build_labels()

    # ----- column roles -------------------------------------------------
    def _detect_roles(self) -> dict[str, str | None]:
        by_key = {header_key(c): c for c in self.columns}
        roles: dict[str, str | None] = {}
        for role, aliases in ROLE_ALIASES.items():
            roles[role] = next((by_key[a] for a in aliases if a in by_key), None)
        return roles

    def value(self, record: Record, role: str) -> str | None:
        column = self.roles.get(role)
        return record["fields"].get(column) if column else None

    def key(self, record: Record, role: str) -> str:
        return self._keys[record["id"]].get(role, "")

    def _build_labels(self) -> dict[str, dict[str, str]]:
        """For each grouping key choose the most common cleaned spelling."""
        labels: dict[str, dict[str, str]] = {}
        for role in self.roles:
            seen: dict[str, Counter[str]] = {}
            for r in self._records:
                value = self.value(r, role)
                if value:
                    seen.setdefault(normalize(value), Counter())[squash(value)] += 1
            labels[role] = {k: c.most_common(1)[0][0] for k, c in seen.items()}
        return labels

    def label(self, role: str, key: str) -> str:
        return self._labels.get(role, {}).get(key, key)

    # ----- records ------------------------------------------------------
    def all_records(self) -> list[Record]:
        return list(self._records)

    def get_record(self, record_id: int) -> Record | None:
        return self._by_id.get(record_id)

    def __len__(self) -> int:
        return len(self._records)

    # ----- unique lists -------------------------------------------------
    def _groups(self, role: str, records: list[Record] | None = None) -> list[dict[str, Any]]:
        counts: Counter[str] = Counter()
        for r in records if records is not None else self._records:
            key = self.key(r, role)
            if key:
                counts[key] += 1
        groups = [{"name": self.label(role, k), "count": n} for k, n in counts.items()]
        return sorted(groups, key=lambda g: g["name"].casefold())

    def categories(self) -> list[dict[str, Any]]:
        return self._groups("category")

    def subcategories(self, category: str | None = None) -> list[dict[str, Any]]:
        records = self._records
        if category:
            wanted = normalize(category)
            records = [r for r in records if self.key(r, "category") == wanted]
        groups = self._groups("subcategory", records)
        for group in groups:
            sub_key = normalize(group["name"])
            cats = {
                self.label("category", self.key(r, "category"))
                for r in records
                if self.key(r, "subcategory") == sub_key and self.key(r, "category")
            }
            group["categories"] = sorted(cats, key=str.casefold)
        return groups

    def products(self) -> list[dict[str, Any]]:
        groups = self._groups("product")
        for group in groups:
            key = normalize(group["name"])
            group["record_ids"] = [
                r["id"] for r in self._records if self.key(r, "product") == key
            ]
        return groups

    def founders(self) -> list[dict[str, Any]]:
        return self._groups("founder")

    def unique_count(self, role: str) -> int:
        return len({self.key(r, role) for r in self._records if self.key(r, role)})

    def blank_counts(self) -> dict[str, int]:
        return {
            c: sum(1 for r in self._records if r["fields"].get(c) is None)
            for c in self.columns
        }
