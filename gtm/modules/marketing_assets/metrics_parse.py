"""Read a Search Console pages export or a LinkedIn analytics export, and the URL rule that matches a row to an asset. No database here.

A row that cannot be read goes to ``bad`` with its line number; it is never dropped silently and never rejects the file.
Rows of one page and week (daily rows) are added up: clicks and impressions summed, ctr recomputed, position averaged by impressions.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from urllib.parse import urlsplit

from gtm.modules.marketing_ads.parse import decode, parse_date, parse_number

ALIASES: dict[str, tuple[str, ...]] = {
    "url": ("page", "pages", "toppages", "landingpage", "url", "pageurl", "posturl", "postlink", "postlinks", "link", "updateurl", "contenturl"),
    "date": ("date", "day", "week", "weekstart", "weekof", "startdate", "reportingstarts"),
    "clicks": ("clicks", "totalclicks"),
    "impressions": ("impressions", "impr", "totalimpressions"),
    "ctr": ("ctr", "clickthroughrate", "clickthroughratectr"),
    "position": ("position", "averageposition", "avgposition"),
    "reactions": ("reactions", "likes", "totalreactions"),
    "comments": ("comments", "totalcomments"),
    "shares": ("shares", "reposts", "totalshares", "totalreposts"),
    "engagement_rate": ("engagementrate", "engagement"),
}
LOOKUP = {alias: key for key, aliases in ALIASES.items() for alias in aliases}
SEARCH_CONSOLE = ("clicks", "impressions", "ctr", "position")
LINKEDIN = ("impressions", "clicks", "reactions", "comments", "shares", "engagement_rate")
_LINKEDIN_HINTS = {"posturl", "postlink", "postlinks", "reactions", "reposts", "totalreactions", "totalreposts", "engagementrate", "updateurl"}
_RATES = {"ctr", "engagement_rate"}


class ParseError(Exception):
    """The file as a whole cannot be read (no heading row, source unknown, no week)."""


@dataclass
class Row:
    lines: list[int]
    url: str
    week: date
    values: dict[str, Decimal] = field(default_factory=dict)


@dataclass
class Parsed:
    source: str
    rows: list[Row] = field(default_factory=list)
    bad: list[dict[str, object]] = field(default_factory=list)
    rows_total: int = 0


def week_of(day: date) -> date:
    """The Monday of the week the day is in."""
    return day - timedelta(days=day.weekday())


def normalise_url(url: str | None) -> str | None:
    """host/path in lower case: https and http are equal, no www, no query, no fragment, no trailing slash. None when there is no host."""
    text = (url or "").strip()
    if not text:
        return None
    if "://" not in text:
        text = "https://" + text.lstrip("/")
    try:
        parts = urlsplit(text)
        host = (parts.hostname or "").lower()
    except ValueError:
        return None
    if not host or "." not in host:
        return None
    host = host.removeprefix("www.")
    path = re.sub(r"/{2,}", "/", parts.path).rstrip("/").lower()
    return host + path


def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def _delimiter(text: str) -> str:
    lines = [line for line in text.splitlines()[:40] if line.strip()]
    counts = {d: sum(line.count(d) for line in lines) for d in (",", "\t", ";")}
    best = max(counts, key=lambda d: counts[d])
    return best if counts[best] else ","


def detect_source(keys: set[str]) -> str:
    return "linkedin" if keys & _LINKEDIN_HINTS else "search_console"


def _number(key: str, raw: str) -> Decimal:
    text = raw.strip()
    percent = text.endswith("%")
    value, _ = parse_number(text.rstrip("%"))
    if key in _RATES:
        value = value / 100 if percent or value > 1 else value
    return value


def parse(data: bytes, source: str | None = None, week: date | None = None) -> Parsed:
    text = decode(data)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=_delimiter(text))
    header: dict[int, str] | None = None
    result: Parsed | None = None
    merged: dict[tuple[str, date], tuple[Row, Decimal, Decimal]] = {}  # row, impressions, impression-weighted position
    for raw in reader:
        line = reader.line_num
        if header is None:
            if line > 40:
                break
            found = {i: LOOKUP[_norm(cell)] for i, cell in enumerate(raw) if _norm(cell) in LOOKUP}
            if "url" in found.values() and ({"clicks", "impressions"} & set(found.values())):
                header = {i: k for i, k in found.items()}
                keys = {_norm(cell) for cell in raw}
                chosen = source if source in ("search_console", "linkedin") else detect_source(keys)
                result = Parsed(source=chosen)
                if "date" not in header.values() and week is None:
                    raise ParseError("This file has no date column. Choose the week it covers and upload it again.")
            continue
        assert result is not None
        if not any(cell.strip() for cell in raw):
            continue
        result.rows_total += 1
        cells = {key: raw[i].strip() for i, key in header.items() if i < len(raw)}
        url = cells.get("url", "")
        if not url:
            result.bad.append({"line": line, "url": None, "reason": "There is no page address on this line.", "kind": "bad"})
            continue
        try:
            day = parse_date(cells["date"]) if cells.get("date") else week
            if day is None:
                raise ValueError("There is no date on this line.")
            allowed = SEARCH_CONSOLE if result.source == "search_console" else LINKEDIN
            values = {key: _number(key, cell) for key, cell in cells.items() if key in allowed and cell.strip() and cell.strip().lower() not in {"-", "--", "n/a"}}
            if not values:
                raise ValueError("There are no numbers on this line.")
        except ValueError as error:
            result.bad.append({"line": line, "url": url, "reason": str(error), "kind": "bad"})
            continue
        key = (url, week_of(day))
        row, impressions, weighted = merged.get(key) or (Row([], url, week_of(day)), Decimal(0), Decimal(0))
        row.lines.append(line)
        for name, value in values.items():
            if name in ("clicks", "impressions", "reactions", "comments", "shares"):
                row.values[name] = row.values.get(name, Decimal(0)) + value
            elif name not in ("ctr", "position", "engagement_rate") or name not in row.values:
                row.values[name] = value  # a rate or position on a single line is kept as read
        weight = values.get("impressions", Decimal(0))
        if "position" in values:
            impressions, weighted = impressions + weight, weighted + values["position"] * weight
        merged[key] = (row, impressions, weighted)
    if result is None:
        raise ParseError("I could not find a heading row with a page address and clicks or impressions. Check the export and upload it again.")
    for row, impressions, weighted in merged.values():
        if len(row.lines) > 1:  # daily rows added up: recompute the rates
            if row.values.get("impressions"):
                row.values["ctr"] = row.values.get("clicks", Decimal(0)) / row.values["impressions"] if result.source == "search_console" else row.values.get("ctr", Decimal(0))
            if "position" in row.values and impressions:
                row.values["position"] = weighted / impressions
        result.rows.append(row)
    return result
