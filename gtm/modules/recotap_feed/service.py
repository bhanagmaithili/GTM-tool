"""Recotap account scores into the metric store and as signals (C25-3). Runs after the existing daily Recotap pull; the pull, the key and the push are the classic app's.

Numbers (one snapshot a day, source "Recotap sync", manual wins like every sync): accounts with a score, Hot, Warm, engaged (Hot + Warm), average score, accounts with ad activity,
accounts with website intent. Signals: an account whose ad activity or website intent score is above zero and whose Recotap date moved in the last 7 days gets ONE signal per kind per
week (the same idempotency key as every marketing signal), on its account, behind the marketing-signals switch (OFF by default: nothing is kept while it is off).
Tier 1 numbers wait for the Tier 1 list to exist in the CRM. Nothing here writes to Recotap.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.intent import marketing
from gtm.modules.intent.marketing import Company, MarketingEvent
from gtm.modules.tool_sync.service import write_values
from gtm.modules.tool_sync.spec import Site

SOURCE = "Recotap sync"
HOT, WARM = 72, 45  # the same cut-offs as the classic app's Hot/Warm labels
RECENT = timedelta(days=7)
SIGNAL_CAP = 500
KINDS = (
    ("advertising_activity_score", "ad_engagement", "linkedin_ads", "Recotap ad activity score"),
    ("website_intent_score", "high_intent_page_visit", "website", "Recotap website intent score"),
)
_ROWS = text(
    "SELECT domain, name, company_id, score, advertising_activity_score, website_intent_score, last_account_date FROM recotap_accounts WHERE source = 'recotap' AND domain IS NOT NULL"
)


def numbers(rows: list[Any]) -> list[Site]:
    scores = [int(r.score) for r in rows if (r.score or 0) > 0]
    hot, warm = sum(1 for s in scores if s >= HOT), sum(1 for s in scores if WARM <= s < HOT)
    return [
        Site("recotap_accounts_scored", float(len(scores)), "count"),
        Site("recotap_accounts_hot", float(hot), "count"),
        Site("recotap_accounts_warm", float(warm), "count"),
        Site("recotap_engaged_accounts", float(hot + warm), "count"),
        Site("recotap_avg_score", sum(scores) / len(scores) if scores else 0.0, "score"),
        Site(
            "recotap_accounts_ad_active",
            float(sum(1 for r in rows if (r.advertising_activity_score or 0) > 0)),
            "count",
        ),
        Site("recotap_accounts_site_active", float(sum(1 for r in rows if (r.website_intent_score or 0) > 0)), "count"),
    ]


def _aware(value: datetime | None) -> datetime | None:
    return None if value is None else value if value.tzinfo else value.replace(tzinfo=UTC)


def signal_events(rows: list[Any], now: datetime) -> tuple[list[MarketingEvent], dict[str, dict[str, Any]]]:
    """One event per account, kind and Recotap activity date for accounts Recotap moved in the last 7 days: the key is the activity date itself, so the same activity is one signal however many days it stays "recent". Newest first, capped."""
    events, links = [], {}
    recent = [r for r in rows if (moved := _aware(r.last_account_date)) is not None and now - moved <= RECENT]
    for r in sorted(recent, key=lambda r: _aware(r.last_account_date), reverse=True):
        for column, kind, source, label in KINDS:
            value = getattr(r, column) or 0
            if value <= 0:
                continue
            key = hashlib.sha1(
                f"{r.domain}|{kind}|{_aware(r.last_account_date).date().isoformat()}".encode()
            ).hexdigest()[:20]  # noqa: S324  a fingerprint, not a secret
            event = MarketingEvent(
                event_id=f"recotap-feed:{key}", type=kind, occurred_at=_aware(r.last_account_date), company=Company(domain=r.domain, name=r.name), source=source,
                detail=f"{label} {value}",
            )  # fmt: skip
            events.append(event)
            if r.company_id:
                links[event.event_id] = {"company_id": r.company_id}
            if len(events) >= SIGNAL_CAP:
                return events, links
    return events, links


async def switch_on(session: AsyncSession) -> bool:
    """The feed's own switch (marketing_tool_connections, tool ``recotap_feed``). A missing table or row is OFF; a failed read is OFF and leaves the transaction as it was."""
    try:
        async with session.begin_nested():
            return bool(
                await session.scalar(text("SELECT enabled FROM marketing_tool_connections WHERE tool = 'recotap_feed'"))
            )
    except Exception:  # noqa: BLE001
        return False


async def feed(session: AsyncSession, now: datetime | None = None) -> dict[str, Any]:
    """The step after the daily pull: write today's numbers, then the week's signals. Commits. Does NOTHING while its own switch (tool row ``recotap_feed``) is off."""
    now = now or datetime.now(UTC)
    if not await switch_on(session):
        return {
            "switch_off": True,
            "accounts": 0,
            "numbers_written": 0,
            "numbers_skipped_manual": 0,
            "signals_stored": 0,
            "signals_duplicate": 0,
            "signals_off": True,
        }
    rows = (await session.execute(_ROWS)).all()
    written, skipped = await write_values(
        session, datetime.combine(now.date(), datetime.min.time()), SOURCE, numbers(rows)
    )
    events, links = signal_events(rows, now)
    stored = duplicates = 0
    disabled = False
    for start in range(0, len(events), 100):  # ingest takes 100 events at a time
        batch = events[start : start + 100]
        result = await marketing.ingest(
            session,
            batch,
            now.replace(tzinfo=None),
            {e.event_id: links[e.event_id] for e in batch if e.event_id in links},
        )
        disabled, stored, duplicates = result.disabled, stored + result.stored, duplicates + result.duplicates
        if disabled:
            break
    await session.commit()
    return {
        "accounts": len(rows),
        "numbers_written": written,
        "numbers_skipped_manual": skipped,
        "signals_stored": stored,
        "signals_duplicate": duplicates,
        "signals_off": disabled,
    }
