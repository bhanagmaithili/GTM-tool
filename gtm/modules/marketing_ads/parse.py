"""Tolerant parsers for LinkedIn Campaign Manager and Reddit Ads CSV exports.

Header variants, a byte-order mark, UTF-16 exports, preamble lines above the header, quoted amounts with a currency sign and thousands commas are all read.
A row that cannot be read is reported with its line number in ``bad``; it is never dropped silently and never rejects the file.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

PLATFORMS = ("linkedin", "reddit")
_ALIASES: dict[str, tuple[str, ...]] = {
    "date": ("date", "day", "startdate", "startdateinutc", "reportingstarts", "datestart"),
    "date_end": ("enddate", "enddateinutc", "reportingends", "dateend"),
    "campaign": ("campaignname", "campaign"),
    "campaign_id": ("campaignid",),
    "ad_group": ("adgroupname", "adgroup", "adsetname", "adset"),
    "ad": ("adname", "adcreativename", "creativename", "creative"),
    "spend": ("totalspent", "spend", "amountspent", "totalspend", "cost", "amountspentusd", "spentusd"),
    "currency": ("currency", "currencycode"),
    "impressions": ("impressions", "impr"),
    "clicks": ("clicks", "totalclicks"),
    "conversions": ("conversions", "totalconversions", "externalwebsiteconversions", "results"),
    "leads": ("leads", "oneclickleads", "leadformopens"),
}
_LOOKUP = {alias: key for key, aliases in _ALIASES.items() for alias in aliases}
_LINKEDIN = {"totalspent", "startdateinutc", "enddateinutc", "campaigngroupname", "campaigngroup", "clickthroughrate", "averagecpc"}
_REDDIT = {"adgroupname", "adgroup", "ecpm", "ecpc", "amountspent", "subreddit", "postclicks", "postid", "ctr"}
_SYMBOLS = {"$": "USD", "US$": "USD", "€": "EUR", "£": "GBP", "₹": "INR", "A$": "AUD", "C$": "CAD"}
_DATE_FORMATS = ("%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y", "%d/%m/%Y", "%b %d, %Y", "%B %d, %Y", "%d %b %Y", "%d %B %Y", "%m/%d/%y")
_BLANK = {"", "-", "--", "n/a", "na", "null", "none"}
METRICS = ("spend", "impressions", "clicks", "conversions")


class ExportError(Exception):
    """The file as a whole cannot be read (no header, not a known platform)."""


@dataclass
class Parsed:
    platform: str
    rows: list[dict[str, Any]] = field(default_factory=list)
    bad: list[dict[str, Any]] = field(default_factory=list)
    skipped_total_rows: int = 0
    period_from: date | None = None
    period_to: date | None = None


def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def decode(data: bytes) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16")
    if data.startswith(b"\xef\xbb\xbf"):
        return data.decode("utf-8-sig")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _delimiter(text: str) -> str:
    """The separator most used over the first lines (a preamble above the header has few of any)."""
    lines = [line for line in text.splitlines()[:40] if line.strip()]
    counts = {d: sum(line.count(d) for line in lines) for d in (",", "\t", ";")}
    best = max(counts, key=lambda d: counts[d])
    return best if counts[best] else ","


def detect_platform(keys: set[str]) -> str | None:
    li, rd = len(keys & _LINKEDIN), len(keys & _REDDIT - {"ctr"})
    if li and li >= rd:
        return "linkedin"
    if rd:
        return "reddit"
    return None


def parse_number(raw: str) -> tuple[Decimal, str | None]:
    """(amount, currency read from the text, if any). Raises ValueError for text that is not a number."""
    text = raw.strip()
    currency = None
    for symbol, code in sorted(_SYMBOLS.items(), key=lambda kv: -len(kv[0])):
        if symbol in text:
            currency, text = code, text.replace(symbol, "")
            break
    match = re.search(r"\b([A-Z]{3})\b", text)
    if match:
        currency, text = match.group(1), text.replace(match.group(1), "")
    text = text.strip().replace(" ", "").replace(" ", "")
    negative = text.startswith("(") and text.endswith(")")
    text = text.strip("()")
    if "," in text and "." in text:
        text = text.replace(",", "") if text.rfind(".") > text.rfind(",") else text.replace(".", "").replace(",", ".")
    elif "," in text:
        text = text.replace(",", "") if re.fullmatch(r"-?\d{1,3}(,\d{3})+", text) else text.replace(",", ".")
    try:
        value = Decimal(text)
    except InvalidOperation as error:
        raise ValueError(f"'{raw.strip()}' is not a number") from error
    return (-value if negative else value), currency


def parse_date(raw: str) -> date:
    text = raw.strip().split(" ")[0] if re.match(r"^\d{4}-\d{2}-\d{2}[ T]", raw.strip()) else raw.strip()
    text = text.split("T")[0] if re.match(r"^\d{4}-\d{2}-\d{2}T", text) else text
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"'{raw.strip()}' is not a date")


def parse(data: bytes, platform: str | None = None) -> Parsed:
    text = decode(data)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=_delimiter(text))
    header: dict[int, str] | None = None
    keys: set[str] = set()
    result: Parsed | None = None
    for raw in reader:
        line = reader.line_num
        if header is None:
            if line > 40:
                break
            found = {i: _LOOKUP[_norm(cell)] for i, cell in enumerate(raw) if _norm(cell) in _LOOKUP}
            if len(found) >= 3 and "spend" in found.values():
                header, keys = found, {_norm(cell) for cell in raw}
                detected = platform if platform in PLATFORMS else detect_platform(keys)
                if detected is None:
                    raise ExportError("I could not tell whether this is a LinkedIn or a Reddit export. Choose the platform and upload it again.")
                result = Parsed(platform=detected)
                if "conversions" in header.values():
                    header = {i: k for i, k in header.items() if k != "leads"}
            continue
        assert result is not None
        if not any(cell.strip() for cell in raw):
            continue
        _read_row(result, header, raw, line)
    if header is None or result is None:
        raise ExportError("I could not find the column headings (a campaign, spend, impressions and clicks column). Is this the Campaign Manager or Reddit Ads export?")
    dates = [d for row in result.rows for d in (row.get("date"), row.get("date_end")) if d]
    if dates:
        result.period_from, result.period_to = date.fromisoformat(min(dates)), date.fromisoformat(max(dates))
    return result


def _read_row(result: Parsed, header: dict[int, str], raw: list[str], line: int) -> None:
    cells: dict[str, str] = {}
    for index, key in header.items():
        if index < len(raw) and key not in cells:
            cells[key] = raw[index].strip()
    campaign = cells.get("campaign", "")
    if campaign.lower() in {"total", "totals", "grand total"}:
        result.skipped_total_rows += 1
        return
    row: dict[str, Any] = {"line": line, "campaign": campaign, "campaign_id": cells.get("campaign_id") or None, "ad_group": cells.get("ad_group") or None, "ad": cells.get("ad") or None}
    try:
        for key in ("date", "date_end"):
            value = cells.get(key, "")
            row[key] = parse_date(value).isoformat() if value.lower() not in _BLANK else None
        currency = (cells.get("currency") or "").strip().upper() or None
        amounts: dict[str, Decimal] = {}
        for key in ("spend", "impressions", "clicks", "conversions"):
            value = cells.get(key)
            if value is None and key == "conversions":
                value = cells.get("leads")
            if value is None or value.lower() in _BLANK:
                amounts[key] = Decimal(0)
                continue
            number, found = parse_number(value)
            if key == "spend" and found and not currency:
                currency = found
            amounts[key] = number
    except ValueError as error:
        result.bad.append({"line": line, "reason": str(error), "raw": ",".join(raw)[:300]})
        return
    row["currency"] = currency or ("USD" if result.platform == "reddit" else "unknown")
    row["spend"] = format(amounts["spend"], "f")
    for key in ("impressions", "clicks", "conversions"):
        row[key] = int(amounts[key]) if amounts[key] == amounts[key].to_integral_value() else float(amounts[key])
    result.rows.append(row)


def totals(parsed: Parsed) -> dict[str, Any]:
    """Per currency. Spend is never added across currencies."""
    by: dict[str, dict[str, Any]] = {}
    for row in parsed.rows:
        bucket = by.setdefault(row["currency"], {"spend": Decimal(0), "impressions": 0, "clicks": 0, "conversions": 0})
        bucket["spend"] += Decimal(row["spend"])
        for key in ("impressions", "clicks", "conversions"):
            bucket[key] += row[key]
    return {
        "by_currency": {cur: {**b, "spend": format(b["spend"], "f")} for cur, b in sorted(by.items())},
        "rows": len(parsed.rows), "bad_rows": len(parsed.bad), "skipped_total_rows": parsed.skipped_total_rows, "errors": parsed.bad,
    }
