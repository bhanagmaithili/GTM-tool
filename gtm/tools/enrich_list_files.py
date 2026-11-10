"""Reading the list for enrich_listed_contacts: Data's JSON snapshot, the sheet's Main list (.xlsx), a csv with the sheet's headers, or a txt of ids."""
from __future__ import annotations

import csv
import json
import re
import uuid
import zipfile
from dataclasses import dataclass
from html import unescape
from typing import Any

NEEDS = "Needs (missing field the next step uses)"


@dataclass
class Entry:
    contact_id: uuid.UUID
    needs: list[str] | None = None  # what the next step uses, from the sheet or the Data file; None for a plain id list


def _xlsx_rows(path: str, sheet: str = "Main list") -> list[dict[str, str]]:
    """The rows of one sheet as dicts by header, read without a spreadsheet library (the sheets are written with inline strings)."""
    book = zipfile.ZipFile(path)
    names = re.findall(r'<sheet [^>]*name="([^"]+)"[^>]*r:id="([^"]+)"', book.read("xl/workbook.xml").decode())
    rels = dict(re.findall(r'<Relationship [^>]*Id="([^"]+)"[^>]*Target="([^"]+)"', book.read("xl/_rels/workbook.xml.rels").decode())) | {a: b for b, a in re.findall(r'<Relationship [^>]*Target="([^"]+)"[^>]*Id="([^"]+)"', book.read("xl/_rels/workbook.xml.rels").decode())}
    target = next(rels[rid] for name, rid in names if unescape(name) == sheet)
    shared = []
    if "xl/sharedStrings.xml" in book.namelist():
        shared = [unescape(re.sub(r"<[^>]+>", "", item)) for item in re.findall(r"<si>(.*?)</si>", book.read("xl/sharedStrings.xml").decode(), re.S)]
    xml = book.read("xl/" + target.lstrip("/").removeprefix("xl/")).decode()

    def column(ref: str) -> int:
        number = 0
        for char in re.match(r"[A-Z]+", ref).group(0):  # type: ignore[union-attr]
            number = number * 26 + ord(char) - 64
        return number - 1

    rows = []
    for row in re.findall(r"<row [^>]*>(.*?)</row>", xml, re.S):
        cells: dict[int, str] = {}
        for match in re.finditer(r'<c r="([A-Z]+\d+)"([^>]*?)(?:/>|>(.*?)</c>)', row, re.S):
            body = match.group(3) or ""
            inline = re.search(r"<t[^>]*>(.*?)</t>", body, re.S)
            value = re.search(r"<v>(.*?)</v>", body, re.S)
            text = unescape(inline.group(1)) if inline else (shared[int(value.group(1))] if value and 't="s"' in match.group(2) else unescape(value.group(1)) if value else "")
            cells[column(match.group(1))] = text
        rows.append(cells)
    header = [rows[0].get(index, "") for index in range(max(rows[0]) + 1)]
    return [{header[index]: row.get(index, "") for index in range(len(header))} for row in rows[1:]]


def read_list(path: str) -> list[Entry]:
    if path.lower().endswith(".json"):
        # Data's snapshot: {"people": [{"contact_id", "field_needed": ["phone"], ...}]}. A snapshot: every person is checked again against the database before anything is asked.
        with open(path) as handle:
            people = json.load(handle)["people"]
        return _dedupe(Entry(uuid.UUID(item["contact_id"]), [str(name) for name in item.get("field_needed") or []] or None) for item in people)
    if path.lower().endswith(".xlsx"):
        rows = _xlsx_rows(path)
    elif path.lower().endswith(".csv"):
        with open(path, newline="") as handle:
            rows = list(csv.DictReader(handle))
    else:
        with open(path) as handle:
            return _dedupe(Entry(uuid.UUID(line.strip())) for line in handle if line.strip())
    wanted = [row for row in rows if not row.get("Bucket") or row.get("Bucket") == "Stuck now"]
    return _dedupe(Entry(uuid.UUID(row["Contact id"].strip()), [(row.get(NEEDS) or "").strip()] if (row.get(NEEDS) or "").strip() else None) for row in wanted if (row.get("Contact id") or "").strip())


def _dedupe(entries: Any) -> list[Entry]:
    seen: dict[uuid.UUID, Entry] = {}
    for entry in entries:
        seen.setdefault(entry.contact_id, entry)
    return list(seen.values())


