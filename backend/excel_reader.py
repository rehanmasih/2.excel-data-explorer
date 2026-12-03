"""Read an Excel worksheet into plain Python records (read-only)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

Record = dict[str, Any]


class ExcelReadError(Exception):
    """Raised when the workbook cannot be opened or has no usable data."""


@dataclass(frozen=True)
class SheetData:
    """Everything the rest of the app needs to know about the worksheet."""

    source_file: str
    sheet_name: str
    columns: list[str]
    records: list[Record]


class ExcelReader:
    """Opens a workbook with OpenPyXL and converts rows into records.

    The file is opened read-only and is never modified. Each record is
    ``{"id": <Excel row number>, "fields": {<column>: <text or None>}}``.
    Blank cells become ``None``; nothing is invented or removed.
    """

    def __init__(self, path: str | Path, sheet_name: str | None = None) -> None:
        self.path = Path(path)
        self.sheet_name = sheet_name

    @staticmethod
    def clean_header(value: Any, position: int) -> str:
        """Trim and collapse spaces in a header (``'Founder_Name '`` -> ``'Founder_Name'``)."""
        text = " ".join(str(value).split()) if value is not None else ""
        return text or f"Column_{position}"

    @staticmethod
    def clean_value(value: Any) -> str | None:
        """Convert a cell to display text. Blank or whitespace-only -> None."""
        if value is None:
            return None
        if isinstance(value, bool):
            return str(value)
        if isinstance(value, float) and value.is_integer():
            return str(int(value))
        if isinstance(value, (datetime, date)):
            return value.isoformat()
        text = str(value).strip()
        return text or None

    def read(self) -> SheetData:
        if not self.path.is_file():
            raise ExcelReadError(f"Workbook not found: {self.path.name}")
        try:
            workbook = load_workbook(self.path, read_only=True, data_only=True)
        except Exception as exc:  # corrupt or unsupported file
            raise ExcelReadError(f"Could not open workbook: {exc}") from exc
        try:
            sheet_names = [self.sheet_name] if self.sheet_name else workbook.sheetnames
            for name in sheet_names:
                if name not in workbook.sheetnames:
                    raise ExcelReadError(f"Worksheet '{name}' not found.")
                data = self._read_sheet(workbook[name], name)
                if data is not None:
                    return data
            raise ExcelReadError("No worksheet with a header row and data was found.")
        finally:
            workbook.close()

    def _read_sheet(self, sheet: Any, name: str) -> SheetData | None:
        columns: list[str] = []
        records: list[Record] = []
        for row_number, row in enumerate(sheet.iter_rows(values_only=True), start=1):
            if not columns:
                if any(cell not in (None, "") for cell in row):
                    columns = self._build_columns(row)
                continue
            values = [self.clean_value(cell) for cell in row[: len(columns)]]
            values += [None] * (len(columns) - len(values))
            if all(v is None for v in values):
                continue  # completely empty row: not a record
            records.append({"id": row_number, "fields": dict(zip(columns, values))})
        if not columns or not records:
            return None
        return SheetData(self.path.name, name, columns, records)

    def _build_columns(self, header_row: tuple[Any, ...]) -> list[str]:
        last = max(i for i, cell in enumerate(header_row) if cell not in (None, ""))
        columns: list[str] = []
        for position, cell in enumerate(header_row[: last + 1], start=1):
            header = self.clean_header(cell, position)
            while header in columns:  # keep duplicate headers distinct
                header = f"{header}_{position}"
            columns.append(header)
        return columns
