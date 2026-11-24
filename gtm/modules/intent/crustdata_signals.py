"""Intent signals read from Crustdata's company answer: hiring, headcount growth or decline, a recent funding round, and recent news.

One company call serves the account's data and its signals. Each is an IntentSignalRecord in the existing shape (source "crustdata", keyed by the watched domain and the record the watch
runs through), never a trigger: no alert, task or notification comes from it. The same signal (domain, type, date) is written once. Nothing here calls Crustdata.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.intent.models import IntentSignalRecord, IntentWatchRecord

SOURCE = "crustdata"
GROWTH_AT = 10.0  # percent over twelve months before headcount growth (or decline) is worth a signal
FUNDING_WITHIN = timedelta(days=365)
NEWS_WITHIN = timedelta(days=90)


def candidates(raw: dict[str, Any], today: date) -> list[tuple[str, str, str, str]]:
    """(type, polarity, strength, detail) for what the raw company answer shows."""
    found: list[tuple[str, str, str, str]] = []
    hiring = raw.get("hiring") if isinstance(raw.get("hiring"), dict) else {}
    openings = hiring.get("openings_count")
    if isinstance(openings, int | float) and openings > 0:
        growth = (hiring.get("openings_growth_percent") or {}).get("mom") if isinstance(hiring.get("openings_growth_percent"), dict) else None
        rising = isinstance(growth, int | float) and growth > 0
        found.append(("hiring", "positive", "medium" if rising else "low", f"{int(openings)} open roles" + (f", up {growth:g}% on last month" if rising else "")))
    growth_map = raw.get("headcount_growth_percent") if isinstance(raw.get("headcount_growth_percent"), dict) else {}
    yoy = growth_map.get("yoy")
    if isinstance(yoy, int | float) and abs(yoy) >= GROWTH_AT:
        found.append(("headcount_growth" if yoy > 0 else "headcount_decline", "positive" if yoy > 0 else "negative", "medium", f"Headcount {'up' if yoy > 0 else 'down'} {abs(yoy):g}% in twelve months"))
    funding = raw.get("funding") if isinstance(raw.get("funding"), dict) else {}
    when = str(funding.get("last_fundraise_date") or "")[:10]
    try:
        raised = date.fromisoformat(when) if when else None
    except ValueError:
        raised = None
    if raised is not None and timedelta(0) <= today - raised <= FUNDING_WITHIN:
        stage = str(funding.get("last_round_type") or "a round").replace("_", " ")
        amount = funding.get("last_round_amount_usd")
        found.append(("funding", "positive", "high" if today - raised <= timedelta(days=90) else "medium", f"Raised {stage} on {when}" + (f" (${amount / 1e6:g}M)" if isinstance(amount, int | float) and amount else "")))
    news = raw.get("news") if isinstance(raw.get("news"), list) else []
    recent = [n for n in news if isinstance(n, dict) and n.get("title") and _recent(n.get("date"), today)]
    if recent:
        found.append(("news", "positive", "low", f"{len(recent)} recent news item{'s' if len(recent) > 1 else ''}: {recent[0]['title']}"[:300]))
    return found


def _recent(when: Any, today: date) -> bool:
    try:
        return timedelta(0) <= today - date.fromisoformat(str(when)[:10]) <= NEWS_WITHIN
    except ValueError:
        return False


async def write_signals(session: AsyncSession, domain: str, raw: dict[str, Any], now: datetime, company_id: uuid.UUID | None = None) -> list[uuid.UUID]:
    """Add the signals the answer shows that are not already there; returns the new rows' ids (the journal keeps them so an undo can remove them)."""
    watch = await session.scalar(select(IntentWatchRecord).where(IntentWatchRecord.domain == domain))
    if watch is None and company_id is not None:
        watch = await session.scalar(select(IntentWatchRecord).where(IntentWatchRecord.company_id == company_id))
    today, written = now.date(), []
    for kind, polarity, strength, detail in candidates(raw, now.date()):
        seen = await session.scalar(select(IntentSignalRecord.id).where(IntentSignalRecord.domain == domain, IntentSignalRecord.source == SOURCE, IntentSignalRecord.type == kind, IntentSignalRecord.date == today.isoformat()).limit(1))
        if seen is not None:
            continue
        row = IntentSignalRecord(
            id=uuid.uuid4(), domain=domain, deal_id=watch.deal_id if watch else None, sourcing_account_id=watch.sourcing_account_id if watch else None, company_id=company_id, source=SOURCE,
            polarity=polarity, type=kind, detail=detail, date=today.isoformat(), strength=strength, is_trigger=False, created_at=now,
        )  # fmt: skip
        session.add(row)
        written.append(row.id)
    await session.flush()
    return written
