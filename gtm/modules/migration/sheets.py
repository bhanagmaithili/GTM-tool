"""Reading a rep's sheet (spec 31.4): tabs, which column is which, and the rows. Nothing here is kept as a file."""
from __future__ import annotations

import csv
import io
import re
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from gtm.platform.errors import Unprocessable

MAX_BYTES = 25 * 1024 * 1024
MAX_ROWS = 100_000
FIELDS = ("first_name", "last_name", "full_name", "title", "company", "domain", "linkedin_company_url", "email", "phone", "mobile", "linkedin_url", "location", "status", "notes", "last_contacted")
# In order: the first that fits a header wins, so a more specific one comes before a looser one.
_HEADERS: tuple[tuple[str, re.Pattern[str]], ...] = tuple((name, re.compile(pattern)) for name, pattern in (
    ("linkedin_company_url", r"^(company|account|organi[sz]ation).*linkedin|linkedin.*(company|account|organi[sz]ation)"),
    ("linkedin_url", r"linkedin|^li$|^li url$|^profile( url| link)?$"),
    ("first_name", r"^first( ?name)?$|^given name$|^fname$"),
    ("last_name", r"^last( ?name)?$|^surname$|^family name$|^lname$"),
    ("full_name", r"^(full |contact |prospect |lead |person )?name$|^contact$|^prospect$|^person$"),
    ("domain", r"domain|website|^web$|^url$|company url|site"),
    ("company", r"^(company|account|organi[sz]ation|employer|business)( ?name)?$"),
    ("title", r"title|designation|^role$|^position$|^job$"),
    ("email", r"e-?mail"),
    ("mobile", r"mobile|^cell|cell phone"),
    ("phone", r"phone|^tel|contact number|^number$|direct"),
    ("location", r"location|^city$|^region$|^country$|^state$|geography"),
    ("last_contacted", r"last.*(contact|touch|email|call|reach)|contacted (on|date)"),
    ("status", r"status|stage|outcome|disposition"),
    ("notes", r"notes?|comments?|remarks?"),
))  # fmt: skip


@dataclass
class Tab:
    name: str
    headers: list[str]
    rows: list[list[Any]] = field(default_factory=list)
    first_row: int = 2

    @property
    def mapping(self) -> dict[str, str | None]:
        return detect(self.headers)


def _clean_header(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def detect(headers: list[str]) -> dict[str, str | None]:
    """Which field each header holds. Each field goes to its first column; what's left is kept as extra (spec 31.4)."""
    taken: set[str] = set()
    found: dict[str, str | None] = {}
    for header in headers:
        plain = re.sub(r"[_\-]+", " ", header).strip().lower()
        match = next((name for name, pattern in _HEADERS if name not in taken and pattern.search(plain)), None)
        found[header] = match
        if match:
            taken.add(match)
    return found


def _tab_from(name: str, rows: list[list[Any]]) -> Tab | None:
    """The header is the first row that looks like one, as sheets often start with a title or blank lines."""
    filled = [(index, row) for index, row in enumerate(rows) if any(str(cell or "").strip() for cell in row)]
    if not filled:
        return None
    start, header_row = filled[0]
    for index, row in filled[:10]:
        if sum(1 for value in detect([_clean_header(cell) for cell in row]).values() if value) >= 2:
            start, header_row = index, row
            break
    seen: dict[str, int] = {}
    headers = []
    for position, cell in enumerate(header_row):
        header = _clean_header(cell) or f"Column {position + 1}"
        seen[header] = seen.get(header, 0) + 1
        headers.append(header if seen[header] == 1 else f"{header} ({seen[header]})")
    body = [row for row in rows[start + 1:] if any(str(cell or "").strip() for cell in row)]
    return Tab(name=name, headers=headers, rows=body, first_row=start + 2)


def _read_csv(data: bytes) -> list[Tab]:
    try:
        decoded = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        decoded = data.decode("latin-1")
    sample = decoded[:4096]
    delimiter = ";" if sample.count(";") > sample.count(",") and sample.count(";") > sample.count("\t") else "\t" if sample.count("\t") > sample.count(",") else ","
    tab = _tab_from("Sheet", list(csv.reader(io.StringIO(decoded), delimiter=delimiter))[:MAX_ROWS])
    return [tab] if tab else []


def _read_xlsx(data: bytes) -> list[Tab]:
    try:
        book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except (InvalidFileException, zipfile.BadZipFile, KeyError, ValueError, OSError) as error:
        raise Unprocessable("That doesn't open as an Excel file.") from error
    tabs: list[Tab] = []
    try:
        for sheet in book.worksheets:
            rows = [list(row) for _, row in zip(range(MAX_ROWS), sheet.iter_rows(values_only=True), strict=False)]
            tab = _tab_from(sheet.title, rows)
            if tab:
                tabs.append(tab)
    finally:
        book.close()
    return tabs


def read(file_name: str, data: bytes) -> list[Tab]:
    lower = file_name.lower()
    if len(data) > MAX_BYTES:
        raise Unprocessable("That file's over 25 MB.")
    if lower.endswith((".xlsx", ".xlsm")):
        tabs = _read_xlsx(data)
    elif lower.endswith((".csv", ".tsv", ".txt")):
        tabs = _read_csv(data)
    else:
        raise Unprocessable("Upload an .xlsx or .csv file.")
    if not tabs:
        raise Unprocessable("There's nothing in that file.")
    return tabs


def cell_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def when(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)
    text = cell_text(value)
    for pattern in ("%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y", "%m/%d/%y", "%d-%b-%Y", "%d %b %Y", "%b %d, %Y", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(text, pattern)
        except ValueError:
            continue
    return None
