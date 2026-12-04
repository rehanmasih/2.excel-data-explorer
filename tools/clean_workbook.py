"""Merge workbooks, standardise spellings and remove duplicate records.

Usage:  python tools/clean_workbook.py OUTPUT.xlsx INPUT1.xlsx [INPUT2.xlsx ...]
Earlier inputs win ties. Inputs are only read, never modified.
Sheet 1 = cleaned records; sheet 'Removed_Duplicates' = every dropped row.
"""
from __future__ import annotations

import sys
from difflib import SequenceMatcher
from pathlib import Path

from openpyxl import Workbook

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from backend.data_manager import normalize, squash  # noqa: E402
from backend.excel_reader import ExcelReader  # noqa: E402

CATEGORY_FIXES = {"sale and leads": "Sales & Leads"}
SUBCATEGORY_FIXES = {
    "lead generation": "Lead Generation",
    "developer & tools": "Developer & Tools",
    "website - builders": "Website Builders & WordPress",
    "website builders": "Website Builders & WordPress",
    "website builder & wordpress": "Website Builders & WordPress",
    "website builders & wordpress": "Website Builders & WordPress",
    "calendar & schulding": "Calendar & Scheduling",
    "project managment": "Project Management",
    "ecommerec online stores": "Ecommerce",
    "ecommerce": "Ecommerce",
    "crm": "CRM",
    "crm/crm": "CRM",
    "crmclient mangement": "CRM",
}
SIMILAR = 0.85  # product names at least this alike count as the same product


def standardise(fields: dict) -> dict:
    out = {k: (squash(v) if v else None) for k, v in fields.items()}
    for col, fixes in (("Category", CATEGORY_FIXES), ("Subcategory", SUBCATEGORY_FIXES)):
        if out.get(col):
            out[col] = fixes.get(normalize(out[col]), out[col])
    return out


def identity(f: dict) -> tuple[str, str]:
    email, link = normalize(f.get("Email")), normalize(f.get("Link"))
    if "@" in email:
        return ("email", email)
    if link:
        return ("link", link)
    return ("founder", normalize(f.get("Founder_Name")))


def same_product(a: str | None, b: str | None) -> bool:
    a, b = normalize(a), normalize(b)
    if not a and not b:
        return True
    return bool(a and b) and SequenceMatcher(None, a, b).ratio() >= SIMILAR


def clean(paths: list[str]):
    sheets = [ExcelReader(p).read() for p in paths]
    columns = sheets[0].columns
    kept: list[dict] = []
    removed: list[dict] = []
    groups: dict[tuple, list[dict]] = {}
    for sheet in sheets:
        for rec in sheet.records:
            fields = standardise(rec["fields"])
            entry = {"fields": fields, "src": f"{sheet.source_file} row {rec['id']}"}
            match = next((k for k in groups.get(identity(fields), [])
                          if same_product(k["fields"].get("Product_name"), fields.get("Product_name"))), None)
            if match is None:
                groups.setdefault(identity(fields), []).append(entry)
                kept.append(entry)
                continue
            exact = all(normalize(match["fields"].get(c)) == normalize(fields.get(c)) for c in columns)
            # keep the longer product spelling; fill blanks from the duplicate
            if len(fields.get("Product_name") or "") > len(match["fields"].get("Product_name") or ""):
                match["fields"]["Product_name"] = fields["Product_name"]
            for c in columns:
                if not match["fields"].get(c) and fields.get(c):
                    match["fields"][c] = fields[c]
            removed.append({**entry, "kept": match["src"], "exact": exact})
    return columns, kept, removed


def write(out: str, columns: list[str], kept: list[dict], removed: list[dict]) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    ws.append(columns)
    for e in kept:
        row = []
        for c in columns:
            v = e["fields"].get(c)
            row.append(int(v) if c == "Phone.no" and v and v.isdigit() else v)
        ws.append(row)
    log = wb.create_sheet("Removed_Duplicates")
    log.append(columns + ["Removed_From", "Duplicate_Of", "Match_Type"])
    for e in removed:
        log.append([e["fields"].get(c) for c in columns]
                   + [e["src"], e["kept"], "exact repeat" if e["exact"] else "near-duplicate (review)"])
    for sheet in (ws, log):
        for col in sheet.columns:
            width = max(len(str(c.value or "")) for c in col[:60])
            sheet.column_dimensions[col[0].column_letter].width = min(max(width + 2, 10), 50)
        sheet.freeze_panes = "A2"
    wb.save(out)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    cols, kept, removed = clean(sys.argv[2:])
    write(sys.argv[1], cols, kept, removed)
    near = [r for r in removed if not r["exact"]]
    print(f"kept {len(kept)} | removed {len(removed)} ({len(removed) - len(near)} exact, {len(near)} near-duplicate)")
    for r in near:
        print("  near:", r["src"], "->", r["kept"], "|", r["fields"].get("Product_name"), "|", r["fields"].get("Founder_Name"))
