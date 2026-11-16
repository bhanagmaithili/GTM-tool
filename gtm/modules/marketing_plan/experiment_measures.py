"""What an experiment's comparison groups measured (W9): GA4 sessions per group and a CRM-record count per group, both over the experiment's dates.

GA4 sessions: the numbers the Google sync (M2) writes per page into asset_metrics (source 'ga4', metric 'sessions'; the site total is mp_metric_value 'ga4_sessions').
No new key is invented: a group's sessions are the sum over assets whose address matches one of its URL patterns.
CRM-record measure: a reader id from READERS. A reader returns None when it has no source (shown as 'No source yet'), never a zero it did not count.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.intake.models import InboundLeadRecord
from gtm.modules.intake.sequence_start import lead_type
from gtm.modules.marketing_assets.metrics_models import AssetMetric
from gtm.modules.marketing_assets.models import AssetRecord
from gtm.modules.marketing_plan.experiments_models import ExperimentRecord
from gtm.platform.types import utc_now_naive

GA4_SOURCE, GA4_SESSIONS = "ga4", "sessions"
NO_SOURCE = "No source yet"
MAX_GROUPS, MAX_PATTERNS = 2, 20


def _host_path(url: str | None) -> str:
    """The address lower-cased without scheme, www, query or fragment, so a pattern like /compare/ or beacon.li/vs/ matches by plain substring."""
    text = (url or "").strip().lower()
    text = text.split("://", 1)[-1].split("#", 1)[0].split("?", 1)[0]
    return text.removeprefix("www.")


def matches(url: str | None, patterns: list[str]) -> bool:
    """True when the address contains any pattern (case-insensitive, no wildcards). Empty patterns match nothing."""
    address = _host_path(url)
    return bool(address) and any(p.strip().lower() in address for p in patterns if p and p.strip())


def window(record: ExperimentRecord, today: date | None = None) -> tuple[date, date] | None:
    """The experiment's dates; None until it has a start. An open end is today."""
    if record.starts_on is None:
        return None
    return record.starts_on, record.ends_on or (today or utc_now_naive().date())


Reader = Callable[[AsyncSession, list[str], date, date], Awaitable[float | None]]


async def leads_by_landing_page(session: AsyncSession, patterns: list[str], start: date, end: date) -> float | None:
    """Demo leads received in the window whose landing_page_url (lead attribution, intake/attribution.py) matches a pattern. Test leads are left out. None without a pattern."""
    if not [p for p in patterns if p and p.strip()]:
        return None
    rows = await session.execute(
        select(InboundLeadRecord.channel, InboundLeadRecord.form, InboundLeadRecord.raw, InboundLeadRecord.attribution).where(
            InboundLeadRecord.received_at >= datetime.combine(start, time.min, tzinfo=UTC),
            InboundLeadRecord.received_at < datetime.combine(end + timedelta(days=1), time.min, tzinfo=UTC),
            InboundLeadRecord.is_test.is_(False),
            InboundLeadRecord.attribution["landing_page_url"].astext.is_not(None),
        )
    )
    return float(
        sum(1 for channel, form, raw, attribution in rows if lead_type(channel, form, raw) == "demo_request" and matches((attribution or {}).get("landing_page_url"), patterns))
    )


READERS: dict[str, Reader] = {"leads_by_landing_page": leads_by_landing_page}
READER_LABELS = {"leads_by_landing_page": "Demo leads by landing page"}


async def ga4_sessions(session: AsyncSession, patterns: list[str], start: date, end: date) -> float | None:
    """Sum of the Google sync's weekly GA4 sessions over assets matching the patterns; weeks (Mon-Sun) that start in the window. None when no such number exists."""
    rows = (
        await session.execute(
            select(AssetRecord.url, AssetMetric.value).join(AssetMetric, AssetMetric.asset_id == AssetRecord.id).where(
                AssetMetric.source == GA4_SOURCE,
                AssetMetric.metric == GA4_SESSIONS,
                AssetMetric.week_start >= start - timedelta(days=start.weekday()),
                AssetMetric.week_start <= end,
                AssetRecord.url.is_not(None),
            )
        )
    ).all()
    mine = [float(v) for url, v in rows if matches(url, patterns)]
    return sum(mine) if mine else None


async def has_ga4_sessions(session: AsyncSession) -> bool:
    """Whether the Google sync has ever written per-page sessions."""
    return await session.scalar(select(AssetMetric.id).where(AssetMetric.source == GA4_SOURCE, AssetMetric.metric == GA4_SESSIONS).limit(1)) is not None


async def group_values(session: AsyncSession, record: ExperimentRecord) -> list[dict[str, Any]]:
    """One row per group: label, sessions and crm (a number or None), and a note saying why a value is missing."""
    groups = record.groups or []
    span = window(record)
    out: list[dict[str, Any]] = []
    reader = READERS.get(record.crm_measure or "")
    for g in groups:
        patterns = [str(p) for p in g.get("patterns") or []]
        sessions = crm = None
        note = None
        if span is None:
            note = "Set a start date to see numbers."
        else:
            sessions = await ga4_sessions(session, patterns, *span)
            if reader is not None:
                crm = await reader(session, patterns, *span)
            if sessions is None or (reader is not None and crm is None):
                note = NO_SOURCE
        out.append({"label": str(g.get("label") or ""), "patterns": patterns, "sessions": sessions, "crm": crm, "note": note})
    return out
