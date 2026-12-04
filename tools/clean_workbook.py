"""Merge workbooks, standardise spellings and remove duplicate records.

Usage:  python tools/clean_workbook.py [--unique-founders] OUTPUT.xlsx INPUT1.xlsx [INPUT2.xlsx ...]
--unique-founders  also drop every later row whose Founder_Name repeats (first row wins).
Earlier inputs win ties. Inputs are only read, never modified.
Sheet 1 = cleaned records; sheet 'Removed_Duplicates' = every dropped row.
"""
from __future__ import annotations

import re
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


def founder_key(name: str | None) -> str:
    """Founder name ignoring case, spacing and punctuation ('Devin D.' == 'Devin D')."""
    return squash(re.sub(r"[^\w\s]", "", name or "")).casefold()


def clean(paths: list[str], unique_founders: bool = False):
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
    if unique_founders:
        first: dict[str, dict] = {}
        survivors: list[dict] = []
        for entry in kept:
            key = founder_key(entry["fields"].get("Founder_Name"))
            if key and key in first:
                removed.append({**entry, "kept": first[key]["src"], "exact": False, "reason": "repeated founder"})
            else:
                if key:
                    first[key] = entry
                survivors.append(entry)
        kept = survivors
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
                   + [e["src"], e["kept"], e.get("reason") or ("exact repeat" if e["exact"] else "near-duplicate (review)")])
    for sheet in (ws, log):
        for col in sheet.columns:
            width = max(len(str(c.value or "")) for c in col[:60])
            sheet.column_dimensions[col[0].column_letter].width = min(max(width + 2, 10), 50)
        sheet.freeze_panes = "A2"
    wb.save(out)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    args = [a for a in sys.argv[1:] if a != "--unique-founders"]
    cols, kept, removed = clean(args[1:], "--unique-founders" in sys.argv)
    write(args[0], cols, kept, removed)
    near = [r for r in removed if not r["exact"] and not r.get("reason")]
    fnd = [r for r in removed if r.get("reason")]
    print(f"repeated-founder rows removed: {len(fnd)}")
    print(f"kept {len(kept)} | removed {len(removed)} ({len(removed) - len(near)} exact, {len(near)} near-duplicate)")
    for r in near:
        print("  near:", r["src"], "->", r["kept"], "|", r["fields"].get("Product_name"), "|", r["fields"].get("Founder_Name"))
