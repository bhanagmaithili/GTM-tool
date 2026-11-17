"""Loader for the Control panel experiment 'Comparison vs category pages' (marketing 52 ask A2-3, W8; gaps closed in W9).

Fills the experiment's own fields: name, two comparison groups (URL patterns) and the CRM-record measure 'leads_by_landing_page'. The group URL patterns are a proposal to confirm with Vinay.
GA4 sessions per URL are not a new key: the Google sync (M2) writes them per page into asset_metrics (source 'ga4', metric 'sessions'); until it has, the metric says 'No source yet' (rule X-3).
Creates at most one row; an experiment already there under the name is reported and never edited or deleted.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan import experiment_measures, experiments
from gtm.modules.marketing_plan.experiments_models import ExperimentRecord
from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord

NAME = "Comparison vs category pages"
MOTION_KEY = "be-found"
CHANNEL_NAME = "Comparison pages (5 new)"
SESSIONS_KEY = "asset_metrics ga4/sessions"  # M2's per-page GA4 sessions (source 'ga4', metric 'sessions'); site total is mp_metric_value 'ga4_sessions'
CRM_MEASURE = "leads_by_landing_page"
GROUPS = [
    {"label": "Comparison pages", "patterns": ["/compare/", "/vs/"]},
    {"label": "Category pages", "patterns": ["/implementation", "/onboarding"]},
]
HYPOTHESIS = (
    "Comparison pages (Beacon vs a named competitor) bring more demo leads than the category pages (the pillar pages on the topic) for the same visits, "
    "because the buyer comparing vendors is further down the road."
)
CHANGE = (
    "Group A (comparison): the 5 new comparison pages, URL contains /compare/ or /vs/ (to confirm with Vinay). "
    "Group B (category): the pillar and category pages, URL contains /implementation or /onboarding (to confirm). "
    "No dates are set; Harika or Vinay sets them when the first page is live."
)
NO_SOURCE = "No source yet"


async def metric_text(session: AsyncSession) -> tuple[str, list[str]]:
    """The metric line and the gaps behind it. GA4 sessions per URL count as there once the Google sync has written per-page sessions."""
    gaps: list[str] = []
    if await experiment_measures.has_ga4_sessions(session):
        sessions = f"GA4 sessions per URL ({SESSIONS_KEY})"
    else:
        sessions = f"GA4 sessions per URL: {NO_SOURCE} (no Google sync numbers yet)"
        gaps.append(f"GA4 sessions per page are not in the metric store yet (M2's Google sync writes {SESSIONS_KEY}); metric set as '{NO_SOURCE}' (rule X-3). Nothing registered by this loader.")
    gaps.append("The URL patterns of the two groups are a proposal to confirm with Vinay.")
    return f"{sessions}; demo leads by landing page (CRM record, per group)"[:300], gaps


async def plan(session: AsyncSession) -> dict[str, Any]:
    """What the loader would do; writes nothing."""
    motion = await session.scalar(select(MotionRecord).where(MotionRecord.key == MOTION_KEY))
    metric, gaps = await metric_text(session)
    out: dict[str, Any] = {"name": NAME, "motion": MOTION_KEY, "metric": metric, "hypothesis": HYPOTHESIS, "change": CHANGE, "groups": GROUPS, "crm_measure": CRM_MEASURE, "gaps": gaps, "action": "create", "reason": "", "channel": None}
    if motion is None:
        return {**out, "action": "refuse", "reason": f"Motion '{MOTION_KEY}' is not in the Control panel (load the plan first)."}
    rows = (await session.scalars(select(ExperimentRecord).where(ExperimentRecord.motion_id == motion.id))).all()
    if any((r.name or "").strip().lower() == NAME.lower() or r.hypothesis.strip().lower().startswith(NAME.lower()) for r in rows):
        return {**out, "action": "skip-existing", "reason": "An experiment with this name is already there; left as it is."}
    channel = await session.scalar(select(ChannelRecord).where(ChannelRecord.motion_id == motion.id, ChannelRecord.name == CHANNEL_NAME))
    if channel is None:
        gaps.append(f"Channel '{CHANNEL_NAME}' not found; the experiment is created without a channel.")
    out["channel"] = channel.name if channel else None
    out["_motion"], out["_channel_id"] = motion, channel.id if channel else None
    return out


async def apply(session: AsyncSession, *, dry_run: bool = True) -> dict[str, Any]:
    """Dry run by default. With dry_run False creates the one row (through experiments.create, so it gets its trail and Review log line) and flushes; the caller commits."""
    found = await plan(session)
    motion, channel_id = found.pop("_motion", None), found.pop("_channel_id", None)
    if dry_run or found["action"] != "create":
        return found
    values = {"name": NAME, "hypothesis": HYPOTHESIS, "change": CHANGE, "groups": GROUPS, "crm_measure": CRM_MEASURE, "metric": found["metric"], "channel_id": channel_id}
    async with session.begin_nested():  # a failed write leaves nothing behind
        record = await experiments.create(session, motion, None, values)
    found["experiment_id"] = str(record.id)
    return found
