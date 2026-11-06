"""Reading the template back: each tab's rows by column key, with the sheet row number kept for the error list."""
from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from gtm.modules.partner_import.template import BY_NAME, EXAMPLE, MULTI, TABS, column_for
from gtm.platform.errors import Unprocessable

MAX_ROWS = 2000


@dataclass
class Row:
    number: int
    values: dict[str, str] = field(default_factory=dict)

    def get(self, key: str) -> str:
        return self.values.get(key, "")

    def many(self, key: str) -> list[str]:
        return [part.strip() for part in self.get(key).split(MULTI) if part.strip()]


@dataclass
class Sheet:
    rows: list[Row] = field(default_factory=list)
    missing_columns: list[str] = field(default_factory=list)
    skipped: int = 0
    found: bool = False


def _text(value: Any) -> str:
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip() if value is not None else ""


def read(content: bytes) -> dict[str, Sheet]:
    try:
        book = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except (InvalidFileException, zipfile.BadZipFile, OSError, KeyError, ValueError) as error:
        raise Unprocessable("That isn't an .xlsx file. Download the template, fill it in and upload it.") from error
    titles = {title.strip().lower(): title for title in book.sheetnames}
    out: dict[str, Sheet] = {}
    for tab in TABS:
        sheet = out[tab.name] = Sheet()
        title = titles.get(tab.name.lower())
        if title is None:
            continue
        sheet.found = True
        rows = book[title].iter_rows(values_only=True)
        header = next(rows, ())
        keys = {i: found.key for i, h in enumerate(header) if (found := column_for(BY_NAME[tab.name], h))}
        sheet.missing_columns = [c.label for c in tab.columns if c.required and c.key not in keys.values()]
        for number, cells in enumerate(rows, start=2):
            values = {keys[i]: _text(cells[i]) for i in keys if i < len(cells)}
            if not any(values.values()):
                continue
            if any(v.upper().startswith(EXAMPLE) for v in values.values()):
                sheet.skipped += 1
                continue
            if len(sheet.rows) >= MAX_ROWS:
                raise Unprocessable(f"The {tab.name} tab has more than {MAX_ROWS} rows. Split the file.")
            sheet.rows.append(Row(number, values))
    return out
