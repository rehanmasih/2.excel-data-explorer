"""Turns an HTTP-style request into (status, JSON payload).

Shared by the Vercel functions in ``api/`` and the local ``server.py``, so
both behave identically.
"""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from backend.dashboard_service import DashboardService, NotFoundError, ValidationError
from backend.data_manager import DataManager
from backend.excel_reader import ExcelReader, ExcelReadError
from backend.search_engine import SearchEngine

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
ROUTES = (
    "health", "records", "record", "search", "stats",
    "categories", "subcategories", "products", "founders",
)


def find_workbook() -> Path:
    """EXCEL_PATH if set, else data/product_dataset.xlsx, else the first .xlsx in data/."""
    env = os.environ.get("EXCEL_PATH")
    if env:
        return Path(env)
    default = DATA_DIR / "product_dataset.xlsx"
    if default.is_file():
        return default
    found = sorted(p for p in DATA_DIR.glob("*.xlsx") if not p.name.startswith("~$"))
    return found[0] if found else default


@lru_cache(maxsize=1)
def get_service() -> DashboardService:
    """Load the workbook once per server process (read-only)."""
    sheet = ExcelReader(find_workbook(), os.environ.get("EXCEL_SHEET")).read()
    manager = DataManager(sheet)
    return DashboardService(manager, SearchEngine(manager))


class ApiRouter:
    def __init__(self, service_factory=get_service) -> None:
        self._service_factory = service_factory

    def handle(self, method: str, url: str, default_route: str | None = None) -> tuple[int, dict[str, Any]]:
        if method not in ("GET", "HEAD"):
            return 405, {"error": "Method not allowed. This API is read-only (GET)."}
        parsed = urlparse(url)
        params = {k: v[0] for k, v in parse_qs(parsed.query, keep_blank_values=True).items()}
        last = parsed.path.rstrip("/").rsplit("/", 1)[-1]
        route = params.get("route") or (last if last in ROUTES else default_route)
        if route is None and last in ("", "api"):
            return 200, {"name": "Excel Data Explorer API", "endpoints": [f"/api/{r}" for r in ROUTES]}
        if route not in ROUTES:
            return 404, {"error": f"Unknown endpoint: {parsed.path}"}
        try:
            return 200, self._dispatch(route, params)
        except ValidationError as exc:
            return 400, {"error": str(exc)}
        except NotFoundError as exc:
            return 404, {"error": str(exc)}
        except ExcelReadError as exc:
            return 500, {"error": f"Data source problem: {exc}"}
        except Exception:  # never leak internals
            return 500, {"error": "Unexpected server error."}

    def _dispatch(self, route: str, p: dict[str, str]) -> dict[str, Any]:
        service = self._service_factory()
        if route == "health":
            return {"status": "ok", "records": len(service.manager), "workbook": service.manager.source_file}
        if route == "stats":
            return service.stats()
        if route == "categories":
            return service.categories()
        if route == "subcategories":
            return service.subcategories(p.get("category"))
        if route == "products":
            return service.products()
        if route == "founders":
            return service.founders()
        if route == "record":
            return service.record_detail(self._int(p, "id", None))
        if route == "search" and not p.get("q", "").strip():
            raise ValidationError("Missing search text: use ?q=...")
        return service.records_page(
            query=p.get("q", ""),
            category=p.get("category"),
            subcategory=p.get("subcategory"),
            product=p.get("product"),
            founder=p.get("founder"),
            sort_by=p.get("sort") or None,
            descending=p.get("dir", "asc").lower() == "desc",
            page=self._int(p, "page", 1),
            page_size=self._int(p, "page_size", 25),
        )

    @staticmethod
    def _int(params: dict[str, str], name: str, default: int | None) -> int:
        raw = params.get(name)
        if raw in (None, ""):
            if default is None:
                raise ValidationError(f"Missing required parameter: {name}")
            return default
        try:
            return int(raw)
        except ValueError:
            raise ValidationError(f"Parameter '{name}' must be a whole number.") from None


ROUTER = ApiRouter()
