"""Reading a sheet (spec 31.4, 31.16): tabs, which column is which, and the rows. Nothing here is kept as a file."""
from __future__ import annotations

import csv
import io
import re
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

import phonenumbers
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from gtm.platform.errors import Unprocessable

MAX_BYTES = 25 * 1024 * 1024
# The folder's read from Drive by the worker, not sent through a browser, and it holds everything Beacon has.
MAX_FOLDER_BYTES = 150 * 1024 * 1024
MAX_ROWS = 100_000
FIELDS = ("first_name", "last_name", "full_name", "title", "company", "domain", "linkedin_company_url", "email", "email_status", "phone", "mobile", "linkedin_url", "location", "status", "notes", "last_contacted")
# Stored, but never written to (handoff log, 2026-10-31).
PERSONAL_MAIL = frozenset({"gmail.com", "googlemail.com", "yahoo.com", "ymail.com", "outlook.com", "hotmail.com", "live.com", "msn.com", "icloud.com", "me.com", "aol.com", "proton.me", "protonmail.com", "pm.me", "gmx.com", "mail.com"})
_BLANKS = frozenset({"not revealed", "n/a", "na", "-", "--", "none", "null"})
_PHONE_MARKS = {"d": "direct", "m": "mobile"}
# What only the existing-data folder holds (spec 31.16): rows there can be companies and deals too.
EXISTING_FIELDS = (*FIELDS, "phone_2", "owner", "deal_name", "deal_stage", "deal_amount", "deal_close_date", "deal_next_step", "company_industry", "company_employees", "company_hq")
# "Ph number", "Ph.no", and "Ph.numer" as it's sometimes typed.
_PH = r"^ph\.? ?(no|num|number|numer)\b|^ph$"
# In order: the first that fits a header wins, so a more specific one comes before a looser one.
_HEADERS: tuple[tuple[str, re.Pattern[str]], ...] = tuple((name, re.compile(pattern)) for name, pattern in (
    ("linkedin_company_url", r"^(company|account|organi[sz]ation).*linkedin|linkedin.*(company|account|organi[sz]ation)"),
    ("linkedin_url", r"linkedin|^li$|^li (url|profile)$|^profile( url| link)?$"),
    ("first_name", r"^first( ?name)?$|^given name$|^fname$"),
    ("last_name", r"^last( ?name)?$|^surname$|^family name$|^lname$"),
    ("full_name", r"^(full |contact |prospect |lead |person )?name$|^contact$|^prospect$|^person$|^attendee( name)?$"),
    ("domain", r"domain|website|^web$|^url$|company url|site"),
    ("company", r"^(company|accounts?|organi[sz]ation|employer|business)( ?names?)?$"),
    ("title", r"title|designation|^role$|^position$|^job$"),
    ("email_status", r"e-?mail.*(status|valid|verif|quality|grade|deliver|bounce)"),
    # "Email hook" and the like are message text, not an address.
    ("email", r"^(?!.*(hook|subject|body|template|message|draft|opener|sequence|pitch|copy)).*e-?mail"),
    ("mobile", r"mobile|^cell|cell phone"),
    ("phone", rf"phone|^tel|contact number|^number$|direct|{_PH}"),
    ("location", r"location|^city$|^region$|^country$|^state$|geography"),
    ("last_contacted", r"last.*(contact|touch|email|call|reach)|contacted (on|date)"),
    ("status", r"status|stage|outcome|disposition"),
    ("notes", r"notes?|comments?|remarks?"),
))  # fmt: skip


_EXISTING_HEADERS: tuple[tuple[str, re.Pattern[str]], ...] = tuple((name, re.compile(pattern)) for name, pattern in (
    ("phone_2", r"phone ?2|(second|other|alt|alternate|corporate|company) phone|^(phone|ph\.? ?(no|num|number|numer)) ?\(2\)$"),
    ("deal_name", r"^(deal|opportunity|opp)( ?name)?$"),
    ("deal_stage", r"^(deal |pipeline |opportunity )?stage$"),
    ("deal_amount", r"^(deal )?(amount|value|acv|arr)$|deal (amount|value|size)"),
    ("deal_close_date", r"close ?date|expected close"),
    ("deal_next_step", r"next ?step"),
    ("owner", r"owner|^(ae|sdr|rep)( name| email)?$|^assigned( to)?$|sales ?rep|account exec"),
    ("company_industry", r"^(company )?(industry|sector|vertical)$"),
    ("company_employees", r"employee|headcount|company size|^size$"),
    ("company_hq", r"headquarter|^hq$|company (location|city|country)"),
))  # fmt: skip
# A second column of numbers, once the first has gone to phone.
_SECOND_PHONE = ("phone_2", re.compile(rf"phone|{_PH}"))
_PERSON_FIELDS = frozenset({"first_name", "last_name", "full_name", "email", "phone", "mobile", "phone_2", "linkedin_url"})


@dataclass
class Tab:
    name: str
    headers: list[str]
    rows: list[list[Any]] = field(default_factory=list)
    first_row: int = 2
    # Each row's line in the sheet. Blank lines aren't rows, but they do end a block.
    numbers: list[int] = field(default_factory=list)

    @property
    def mapping(self) -> dict[str, str | None]:
        return detect(self.headers)

    def number_of(self, position: int) -> int:
        return self.numbers[position] if position < len(self.numbers) else self.first_row + position


def holds_people(mapping: dict[str, str | None]) -> bool:
    """Whether a tab's columns can name a person, rather than only a company."""
    return bool(_PERSON_FIELDS & set(mapping.values()))


def _clean_header(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def detect(headers: list[str], *, existing: bool = False) -> dict[str, str | None]:
    """Which field each header holds. Each field goes to its first column; what's left is kept as extra (spec 31.4)."""
    patterns = (*_EXISTING_HEADERS, *_HEADERS, _SECOND_PHONE) if existing else _HEADERS
    taken: set[str] = set()
    found: dict[str, str | None] = {}
    for header in headers:
        plain = re.sub(r"[_\-]+", " ", header).strip().lower()
        match = next((name for name, pattern in patterns if name not in taken and pattern.search(plain)), None)
        found[header] = match
        if match:
            taken.add(match)
    return found


def tab_from(name: str, rows: list[list[Any]]) -> Tab | None:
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
    body = [(index + 1, row) for index, row in enumerate(rows) if index > start and any(str(cell or "").strip() for cell in row)]
    return Tab(name=name, headers=headers, rows=[row for _, row in body], first_row=start + 2, numbers=[number for number, _ in body])


def _read_csv(data: bytes) -> list[Tab]:
    try:
        decoded = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        decoded = data.decode("latin-1")
    sample = decoded[:4096]
    delimiter = ";" if sample.count(";") > sample.count(",") and sample.count(";") > sample.count("\t") else "\t" if sample.count("\t") > sample.count(",") else ","
    tab = tab_from("Sheet", list(csv.reader(io.StringIO(decoded), delimiter=delimiter))[:MAX_ROWS])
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
            tab = tab_from(sheet.title, rows)
            if tab:
                tabs.append(tab)
    finally:
        book.close()
    return tabs


def read(file_name: str, data: bytes, *, max_bytes: int = MAX_BYTES) -> list[Tab]:
    lower = file_name.lower()
    if len(data) > max_bytes:
        raise Unprocessable(f"That file's over {max_bytes // (1024 * 1024)} MB.")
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
    text = str(value).strip()
    return "" if text.lower() in _BLANKS else text


def phone_number(value: str) -> tuple[str, str | None]:
    """The number, and what its sheet marks it as: "d+1 555..." a direct line, "m+1 555..." a mobile. One with its country code but no plus gets the plus. What can't be read stays as written."""
    text = value.strip()
    mark = _PHONE_MARKS.get(text[:1].lower()) if text[1:2] == "+" else None
    if mark:
        text = text[1:]
    digits = re.sub(r"\D", "", text)
    candidate = text if text.startswith("+") else f"+{digits}" if len(digits) >= 11 else None
    if candidate:
        try:
            parsed = phonenumbers.parse(candidate, None)
            if phonenumbers.is_possible_number(parsed):
                return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164), mark
        except phonenumbers.NumberParseException:
            pass
    return text, mark


def email_verdict(stated: str) -> tuple[str | None, str]:
    """A stated email status as the CRM's own, with its grade. One it can't read still counts as stated nothing, so a B."""
    plain = re.sub(r"[^a-z]+", " ", (stated or "").lower()).strip()
    if plain in ("a", "b", "c", "d", "f"):
        return None, plain.upper()
    if re.search(r"\b(invalid|bounced?|undeliverable|hard bounce|do not send)\b", plain):
        return "bounced", "F"
    if re.search(r"\b(risky|catch ?all|accept all|unverifiable)\b", plain):
        return "unknown", "C"
    if re.search(r"\b(valid|verified|deliverable|good|ok)\b", plain):
        return "valid", "A"
    return None, "B"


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
