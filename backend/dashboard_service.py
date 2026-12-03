"""Prepares data for the API: statistics, summaries, pages of records."""
from __future__ import annotations

import re
from typing import Any

from backend.data_manager import DataManager
from backend.search_engine import SearchEngine


class ValidationError(ValueError):
    """The request parameters are invalid (HTTP 400)."""


class NotFoundError(LookupError):
    """The requested record does not exist (HTTP 404)."""


class DashboardService:
    MAX_PAGE_SIZE = 200

    def __init__(self, manager: DataManager, engine: SearchEngine) -> None:
        self.manager = manager
        self.engine = engine

    def stats(self) -> dict[str, Any]:
        m = self.manager
        records = m.all_records()
        return {
            "source_file": m.source_file,
            "sheet_name": m.sheet_name,
            "columns": m.columns,
            "roles": m.roles,
            "cards": {
                "total_records": len(m),
                "total_categories": m.unique_count("category"),
                "total_subcategories": m.unique_count("subcategory"),
                "total_products": m.unique_count("product"),
                "total_founders": m.unique_count("founder"),
                "records_with_email": sum(
                    1 for r in records if "@" in (m.value(r, "email") or "")
                ),
                "records_with_phone": sum(
                    1 for r in records if re.search(r"\d", m.value(r, "phone") or "")
                ),
            },
            "blank_counts": m.blank_counts(),
        }

    def records_page(
        self,
        query: str = "",
        category: str | None = None,
        subcategory: str | None = None,
        product: str | None = None,
        founder: str | None = None,
        sort_by: str | None = None,
        descending: bool = False,
        page: int = 1,
        page_size: int = 25,
    ) -> dict[str, Any]:
        if page < 1 or not 1 <= page_size <= self.MAX_PAGE_SIZE:
            raise ValidationError(
                f"page must be >= 1 and page_size between 1 and {self.MAX_PAGE_SIZE}."
            )
        try:
            found = self.engine.search(
                query, category, subcategory, product, founder, sort_by, descending
            )
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        items, pages = self.engine.paginate(found, page, page_size)
        return {
            "columns": self.manager.columns,
            "total": len(found),
            "page": page,
            "page_size": page_size,
            "pages": pages,
            "records": items,
        }

    def record_detail(self, record_id: int) -> dict[str, Any]:
        record = self.manager.get_record(record_id)
        if record is None:
            raise NotFoundError(f"Record {record_id} was not found.")
        related: list[dict[str, Any]] = []
        founder_key = self.manager.key(record, "founder")
        if founder_key:
            related = [
                r
                for r in self.manager.all_records()
                if r["id"] != record_id and self.manager.key(r, "founder") == founder_key
            ]
        return {"columns": self.manager.columns, "record": record, "same_founder": related}

    def categories(self) -> dict[str, Any]:
        return {"categories": self.manager.categories()}

    def subcategories(self, category: str | None = None) -> dict[str, Any]:
        return {"subcategories": self.manager.subcategories(category)}

    def products(self) -> dict[str, Any]:
        return {"products": self.manager.products()}

    def founders(self) -> dict[str, Any]:
        return {"founders": self.manager.founders()}
