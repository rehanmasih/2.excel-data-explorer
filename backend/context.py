"""Wires storage, users, workspace and token signing together."""
from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from backend.excel_reader import ExcelReader, SheetData
from backend.security import TokenSigner
from backend.storage import Store, create_store
from backend.users import UserService
from backend.workspace import Workspace

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"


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


@dataclass
class Context:
    store: Store
    users: UserService
    workspace: Workspace
    signer: TokenSigner


def build_context(store: Store, sheet: SheetData, secret: str | None = None,
                  env: dict[str, str] | None = None) -> Context:
    """SECRET_KEY if provided; otherwise a random secret generated once and kept in storage."""
    if not secret:
        secret = store.get("secret")
        if not secret:
            store.set_if_absent("secret", secrets.token_hex(32))
            secret = store.get("secret")
    return Context(store, UserService(store, env), Workspace(sheet, store), TokenSigner(secret))


@lru_cache(maxsize=1)
def get_context() -> Context:
    sheet = ExcelReader(find_workbook(), os.environ.get("EXCEL_SHEET")).read()
    return build_context(create_store(), sheet, os.environ.get("SECRET_KEY"))
