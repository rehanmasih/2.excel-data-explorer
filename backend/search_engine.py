"""Searching, filtering, sorting and pagination of records."""
from __future__ import annotations

import re

from backend.data_manager import DataManager, normalize
from backend.excel_reader import Record


class SearchEngine:
    """Case-insensitive, partial-match search across every column.

    Every word typed must appear somewhere in the record (AND logic).
    A number-like query (e.g. ``+1 737-704``) is also compared with phone
    numbers using digits only, so formatting does not matter.
    """

    MIN_DIGITS = 3

    def __init__(self, manager: DataManager) -> None:
        self._manager = manager
        phone_col = manager.roles.get("phone")
        self._index: dict[int, tuple[str, str]] = {}
        for record in manager.all_records():
            fields = record["fields"]
            haystack = " ".join(v for v in fields.values() if v).casefold()
            digits = re.sub(r"\D", "", fields.get(phone_col) or "") if phone_col else ""
            self._index[record["id"]] = (haystack, digits)

    def search(
        self,
        query: str = "",
        category: str | None = None,
        subcategory: str | None = None,
        product: str | None = None,
        founder: str | None = None,
        sort_by: str | None = None,
        descending: bool = False,
    ) -> list[Record]:
        results = self._manager.all_records()
        for role, wanted in (
            ("category", category),
            ("subcategory", subcategory),
            ("product", product),
            ("founder", founder),
        ):
            if wanted:
                key = normalize(wanted)
                results = [r for r in results if self._manager.key(r, role) == key]
        tokens = normalize(query).split()
        if tokens:
            results = [r for r in results if self._matches(r, tokens)]
        if sort_by:
            results = self.sort(results, sort_by, descending)
        return results

    def _matches(self, record: Record, tokens: list[str]) -> bool:
        haystack, digits = self._index[record["id"]]
        for token in tokens:
            if token in haystack:
                continue
            token_digits = re.sub(r"\D", "", token)
            if (
                len(token_digits) >= self.MIN_DIGITS
                and not re.search(r"[a-z]", token)
                and token_digits in digits
            ):
                continue
            return False
        return True

    def sort(self, records: list[Record], column: str, descending: bool = False) -> list[Record]:
        if column not in self._manager.columns:
            raise ValueError(f"Unknown column: {column}")

        def natural(record: Record) -> tuple[int, int | str]:
            value = record["fields"][column]
            return (0, int(value)) if value.isdigit() else (1, value.casefold())

        filled = [r for r in records if r["fields"][column] is not None]
        blank = [r for r in records if r["fields"][column] is None]
        return sorted(filled, key=natural, reverse=descending) + blank  # blanks always last

    @staticmethod
    def paginate(items: list[Record], page: int, page_size: int) -> tuple[list[Record], int]:
        """Return (items on this page, total number of pages)."""
        pages = max(1, -(-len(items) // page_size))
        start = (page - 1) * page_size
        return items[start : start + page_size], pages
