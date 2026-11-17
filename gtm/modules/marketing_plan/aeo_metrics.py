"""AI answers (AEO) audit: the per-engine numbers the Studio agent may send beside its findings, kept as metric values (A4-2).

Import-tolerant on purpose. The answer is still the agent's JSON {findings, summary}; an additive ``metrics`` list is read when it is there and ignored when it is not:
``{"metrics": [{"engine": "ChatGPT", "mentions": 12, "citations": 3, "share_of_voice": 18.5, "as_of": "2026-11-17"}]}``
Each engine writes aeo_<engine>_mentions, aeo_<engine>_citations and aeo_<engine>_share_of_voice (percent). A number someone typed for the same key and day wins and is left alone.
A bad entry is skipped with its reason, never the whole answer. It only runs for the ai_answers audit, which is OFF until its own switch is on.
"""
from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan.metric_models import MetricValueRecord

SOURCE = "AI answers audit (Studio)"
FIELDS = {"mentions": ("count", ("mentions", "mention_count")), "citations": ("count", ("citations", "cited")), "share_of_voice": ("percent", ("share_of_voice", "visibility", "sov"))}
MAX_ENGINES = 20


def engine_slug(name: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(name or "").lower()).strip("_")[:30]


def _day(value: Any, fallback: datetime) -> datetime:
    try:
        d = date.fromisoformat(str(value)[:10])
        return datetime(d.year, d.month, d.day)
    except ValueError:
        return datetime(fallback.year, fallback.month, fallback.day)


def _number(value: Any) -> Decimal | None:
    if isinstance(value, bool) or value in (None, ""):
        return None
    try:
        number = Decimal(str(value).strip().rstrip("%"))
    except InvalidOperation:
        return None
    return number if number.is_finite() and number >= 0 else None


async def take_in(session: AsyncSession, out: dict[str, Any], now: datetime) -> list[str]:
    """Write the metrics block; returns what was skipped and why. Does not commit."""
    block = out.get("metrics")
    if not isinstance(block, list):
        return []
    skipped: list[str] = []
    for entry in block[:MAX_ENGINES]:
        slug = engine_slug(entry.get("engine")) if isinstance(entry, dict) else ""
        if not slug:
            skipped.append("an entry without an engine name")
            continue
        as_of = _day(entry.get("as_of"), now)
        for field, (unit, names) in FIELDS.items():
            raw = next((entry[n] for n in names if n in entry), None)
            if raw is None:
                continue
            number = _number(raw)
            if number is None or (field == "share_of_voice" and number > 100):
                skipped.append(f"{slug} {field}: {raw!r} is not a usable number")
                continue
            key = f"aeo_{slug}_{field}"
            typed = await session.scalar(select(MetricValueRecord.id).where(MetricValueRecord.metric_key == key, MetricValueRecord.as_of == as_of, MetricValueRecord.source != SOURCE).limit(1))
            if typed is not None:
                skipped.append(f"{key}: a typed number for that day wins")
                continue
            await session.execute(delete(MetricValueRecord).where(MetricValueRecord.metric_key == key, MetricValueRecord.as_of == as_of, MetricValueRecord.source == SOURCE))  # a repeat replaces, never doubles
            session.add(MetricValueRecord(metric_key=key, value=number, unit=unit, as_of=as_of, source=SOURCE, note="; ".join(skipped)[:200] or None))
    return skipped
