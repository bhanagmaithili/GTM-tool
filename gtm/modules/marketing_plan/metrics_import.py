"""CSV import for the outside-tool metric store (Ask 6): source, key, value, as-of per row, with a dry run. Nothing is stored on a dry run.

A row that cannot be read is listed with its line and never stops the rest. A row already stored (same key, source, as-of and value) is skipped, so the same file twice adds nothing.
"""
from __future__ import annotations

import csv
import io
import re
import uuid
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_ads.parse import decode, parse_date
from gtm.modules.marketing_plan import edit
from gtm.modules.marketing_plan.metric_models import MetricValueRecord
from gtm.platform.errors import NotFound, Unprocessable
from gtm.platform.types import utc_now_naive

MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 5000
_ALIASES = {
    "source": ("source", "tool", "system"),
    "key": ("key", "metric", "metrickey", "metricname"),
    "value": ("value", "number", "amount"),
    "as_of": ("asof", "date", "day", "asofdate"),
    "unit": ("unit",),
    "motion": ("motion", "motionkey"),
    "note": ("note", "notes", "comment"),
}
_LOOKUP = {a: k for k, v in _ALIASES.items() for a in v}


class MetricImportRow(BaseModel):
    line: int
    metric_key: str | None = None
    status: str = Field(description="'new' (would be stored / stored), 'duplicate' (already stored, skipped) or 'bad' (could not be read).")
    reason: str | None = None


class MetricImportResult(BaseModel):
    dry_run: bool
    rows_total: int
    added: int = Field(description="Rows stored, or that would be stored on a dry run.")
    duplicates: int
    bad: int
    rows: list[MetricImportRow] = Field(description="Every row with its outcome (first 500).")


def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def _delimiter(text: str) -> str:
    lines = [ln for ln in text.splitlines()[:20] if ln.strip()]
    counts = {d: sum(ln.count(d) for ln in lines) for d in (",", "\t", ";")}
    best = max(counts, key=lambda d: counts[d])
    return best if counts[best] else ","


async def run(session: AsyncSession, actor_id: uuid.UUID, data: bytes, dry_run: bool) -> MetricImportResult:
    if len(data) > MAX_BYTES:
        raise Unprocessable("This file is over 2 MB.")
    text = decode(data)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=_delimiter(text))
    header: dict[int, str] | None = None
    rows: list[MetricImportRow] = []
    pending: list[tuple[int, MetricValueRecord]] = []
    motions: dict[str, uuid.UUID] = {}
    seen: set[tuple[str, str, datetime, Decimal]] = set()
    total = 0
    now = utc_now_naive()
    for raw in reader:
        line = reader.line_num
        if header is None:
            found = {i: _LOOKUP[_norm(c)] for i, c in enumerate(raw) if _norm(c) in _LOOKUP}
            if {"source", "key", "value", "as_of"} <= set(found.values()):
                header = found
            elif line > 20:
                break
            continue
        if not any(c.strip() for c in raw):
            continue
        total += 1
        if total > MAX_ROWS:
            raise Unprocessable(f"Over {MAX_ROWS} rows. Split the file.")
        cells = {k: raw[i].strip() for i, k in header.items() if i < len(raw)}
        key = re.sub(r"\s+", "_", cells.get("key", "").lower())[:80]
        try:
            if not key:
                raise ValueError("There is no metric key on this line.")
            source = cells.get("source", "")[:200]
            if not source:
                raise ValueError("Say where the number came from (the source column).")
            try:
                value = Decimal(cells.get("value", "").replace(",", "").replace("%", ""))
            except InvalidOperation:
                raise ValueError(f"'{cells.get('value', '')}' is not a number.") from None
            if value.is_nan() or value.is_infinite() or abs(value) >= Decimal(10) ** 14:
                raise ValueError("This number is too large.")
            as_of = datetime.combine(parse_date(cells.get("as_of", "")), datetime.min.time())
            if as_of > now:
                raise ValueError("The as-of date is in the future.")
            motion_id = None
            if cells.get("motion"):
                m = cells["motion"]
                if m not in motions:
                    try:
                        motions[m] = (await edit.motion_of(session, m)).id
                    except NotFound:
                        raise ValueError(f"No motion '{m}' in the plan.") from None
                motion_id = motions[m]
        except ValueError as error:
            rows.append(MetricImportRow(line=line, metric_key=key or None, status="bad", reason=str(error)))
            continue
        ident = (key, source, as_of, value)
        stored = await session.scalar(select(MetricValueRecord.id).where(MetricValueRecord.metric_key == key, MetricValueRecord.source == source, MetricValueRecord.as_of == as_of, MetricValueRecord.value == value).limit(1))
        if ident in seen or stored:
            rows.append(MetricImportRow(line=line, metric_key=key, status="duplicate", reason="Already stored with this value."))
            continue
        seen.add(ident)
        rows.append(MetricImportRow(line=line, metric_key=key, status="new"))
        pending.append((line, MetricValueRecord(metric_key=key, motion_id=motion_id, value=value, unit=(cells.get("unit") or None), as_of=as_of, source=source, note=(cells.get("note") or None), entered_by_id=actor_id)))
    if header is None:
        raise Unprocessable("This file needs the headings source, key, value and as_of (date).")
    if not dry_run:
        for _, record in pending:
            session.add(record)
        await session.commit()
    return MetricImportResult(
        dry_run=dry_run, rows_total=total, added=len(pending), duplicates=sum(r.status == "duplicate" for r in rows), bad=sum(r.status == "bad" for r in rows), rows=rows[:500],
    )  # fmt: skip
