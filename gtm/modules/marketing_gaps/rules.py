"""The Motion A gap rule (Marketing agent, 16 Nov). No database here."""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from decimal import Decimal

from gtm.modules.marketing_ads.parse import decode, parse_number

MIN_IMPRESSIONS = 50
POSITION_LOW, POSITION_HIGH = Decimal(8), Decimal(30)
CTR_FLOOR = Decimal("0.01")
OWNER = "Vinay"
_BRAND = ("beaconli", "rarebits")
_QUESTION = re.compile(r"^(what|how|why|which|who|when|where|can|does|do|is|are|should|best|top)\b|\?", re.I)
_ANSWER_PATH = re.compile(r"/(faq|faqs|glossary|what-is|how-to|guide|guides|questions?)(/|-|$)", re.I)
_ALIASES = {
    "text": ("query", "queries", "topqueries", "searchquery", "page", "pages", "toppages", "url"),
    "clicks": ("clicks",),
    "impressions": ("impressions", "impr"),
    "ctr": ("ctr", "clickthroughrate"),
    "position": ("position", "averageposition", "avgposition"),
}
_LOOKUP = {a: k for k, v in _ALIASES.items() for a in v}


def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def page_path(url: str) -> str:
    """The path of a page address, so the host (beacon.li) never counts as a brand match."""
    rest = url.split("://", 1)[-1]
    return "/" + rest.split("/", 1)[1] if "/" in rest else ""


def is_branded(kind: str, text: str) -> bool:
    """Queries: beacon li, beacon.li, beaconli, rare bits (spaces and dots ignored). Pages are judged on the path only."""
    value = page_path(text) if kind == "page" else text
    return any(term in re.sub(r"[^a-z0-9]", "", value.lower()) for term in _BRAND)


def is_gap(impressions: int, position: Decimal, ctr: Decimal) -> str | None:
    """The reason a row is a gap, or None."""
    if impressions < MIN_IMPRESSIONS:
        return None
    if POSITION_LOW <= position <= POSITION_HIGH:
        return "position_8_30"
    if ctr < CTR_FLOOR and position <= 10:
        return "low_ctr_top_10"
    return None


def channel_of(kind: str, text: str) -> str:
    """AEO for question-shaped queries and answer-style pages, else SEO. A working rule, to be confirmed by Marketing."""
    return "AEO" if (_QUESTION.search(text) if kind == "query" else _ANSWER_PATH.search(text)) else "SEO"


@dataclass
class ParsedRow:
    line: int
    text: str
    clicks: int
    impressions: int
    ctr: Decimal
    position: Decimal


@dataclass
class ParsedSearch:
    kind: str
    rows: list[ParsedRow] = field(default_factory=list)
    bad: list[dict[str, object]] = field(default_factory=list)
    rows_total: int = 0


class SearchParseError(Exception):
    pass


def _delimiter(text: str) -> str:
    lines = [ln for ln in text.splitlines()[:40] if ln.strip()]
    counts = {d: sum(ln.count(d) for ln in lines) for d in (",", "\t", ";")}
    best = max(counts, key=lambda d: counts[d])
    return best if counts[best] else ","


def parse(data: bytes) -> ParsedSearch:
    """A Search Console Queries or Pages export. Kind is read from the first heading (Query / Top queries vs Page / Top pages)."""
    text = decode(data)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=_delimiter(text))
    header: dict[int, str] | None = None
    result: ParsedSearch | None = None
    for raw in reader:
        line = reader.line_num
        if header is None:
            if line > 40:
                break
            found = {i: _LOOKUP[_norm(c)] for i, c in enumerate(raw) if _norm(c) in _LOOKUP}
            if "text" in found.values() and "impressions" in found.values() and "position" in found.values():
                header = found
                first = next(_norm(c) for i, c in enumerate(raw) if found.get(i) == "text")
                result = ParsedSearch(kind="query" if "quer" in first else "page")
            continue
        assert result is not None
        if not any(c.strip() for c in raw):
            continue
        result.rows_total += 1
        cells = {k: raw[i].strip() for i, k in header.items() if i < len(raw)}
        label = cells.get("text", "")
        try:
            if not label:
                raise ValueError("There is no query or page on this line.")
            impressions = int(parse_number(cells["impressions"])[0])
            position = parse_number(cells["position"])[0]
            clicks = int(parse_number(cells["clicks"])[0]) if cells.get("clicks") else 0
            if cells.get("ctr"):
                raw_ctr = cells["ctr"]
                value = parse_number(raw_ctr.rstrip("%"))[0]
                ctr = value / 100 if raw_ctr.endswith("%") or value > 1 else value
            else:
                ctr = Decimal(clicks) / Decimal(impressions) if impressions else Decimal(0)
        except (ValueError, KeyError, ArithmeticError) as error:
            result.bad.append({"line": line, "text": label or None, "reason": str(error) or "The numbers on this line cannot be read."})
            continue
        result.rows.append(ParsedRow(line, label, clicks, impressions, ctr, position))
    if result is None:
        raise SearchParseError("This is not a Search Console export. It needs a Query or Page column with Impressions and Position.")
    return result
