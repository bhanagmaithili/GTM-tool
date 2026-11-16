"""Loader for the Control panel experiment 'Comparison vs category pages' (marketing 52 ask A2-3).

Reuses the CP1e experiment model as it is: one row with free text hypothesis, change and metric (no name, no filter, no group fields, no CRM-record measure).
So the name leads the hypothesis, the two page groups go in the change text, and the metric text says what is measured and what has no source yet (rule X-3).
Creates at most one row; an experiment already there under the name is reported and never edited or deleted.
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan import experiments
from gtm.modules.marketing_plan.experiments_models import ExperimentRecord
from gtm.modules.marketing_plan.metric_models import MetricValueRecord
from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord

NAME = "Comparison vs category pages"
MOTION_KEY = "be-found"
CHANNEL_NAME = "Comparison pages (5 new)"
SESSIONS_KEY = "ga4_sessions_by_url"  # the key a GA4 sessions-per-URL sync would write; not in the documented metric keys today (CF-3 sync not built)
HYPOTHESIS = (
    f"{NAME}: comparison pages (Beacon vs a named competitor) bring more demo leads than the category pages (the pillar pages on the topic) for the same visits, "
    "because the buyer comparing vendors is further down the road."
)
CHANGE = (
    "Group A (comparison): the 5 new comparison pages, matched by URL pattern /compare/ or /vs/ (to confirm with Vinay), asset kind 'comparison page'. "
    "Group B (category): the pillar and category pages, every other page under /implementation* and /onboarding* (to confirm). "
    "Compare, group against group: GA4 sessions per URL, and demo leads whose landing_page_url (lead attribution) falls in each group. "
    "The two groups live in this text because an experiment holds no group definition; no dates are set, Harika or Vinay sets them when the first page is live."
)
NO_SOURCE = "No source yet"


async def metric_text(session: AsyncSession) -> tuple[str, list[str]]:
    """The metric line and the gaps behind it. A key counts as registered when a value was ever written under it (the metric store has no key list)."""
    gaps: list[str] = []
    has_sessions = await session.scalar(select(MetricValueRecord.id).where(MetricValueRecord.metric_key == SESSIONS_KEY).limit(1)) is not None
    if has_sessions:
        sessions = f"GA4 sessions per URL (key {SESSIONS_KEY})"
    else:
        sessions = f"GA4 sessions per URL: {NO_SOURCE} (key {SESSIONS_KEY} missing)"
        gaps.append(f"Metric key {SESSIONS_KEY} (GA4 sessions per URL, CF-3) is not registered; metric set as '{NO_SOURCE}' (rule X-3). Nothing registered by this loader.")
    gaps.append("Demo leads by landing page: the experiment model has no CRM-record measure, so it is named in the metric text only. The reader exists (gtm/modules/intake/attribution.py, landing_page_url) but nothing links it to an experiment.")
    gaps.append("Two-group definition: the model has no group, URL-pattern or asset-kind field; it is written into the change text. The URL patterns are a proposal to confirm.")
    return f"{sessions}; demo leads by landing page (read from the lead, not yet linked)"[:300], gaps


async def plan(session: AsyncSession) -> dict[str, Any]:
    """What the loader would do; writes nothing."""
    motion = await session.scalar(select(MotionRecord).where(MotionRecord.key == MOTION_KEY))
    metric, gaps = await metric_text(session)
    out: dict[str, Any] = {"name": NAME, "motion": MOTION_KEY, "metric": metric, "hypothesis": HYPOTHESIS, "change": CHANGE, "gaps": gaps, "action": "create", "reason": "", "channel": None}
    if motion is None:
        return {**out, "action": "refuse", "reason": f"Motion '{MOTION_KEY}' is not in the Control panel (load the plan first)."}
    rows = (await session.scalars(select(ExperimentRecord).where(ExperimentRecord.motion_id == motion.id))).all()
    if any(r.hypothesis.strip().lower().startswith(NAME.lower()) for r in rows):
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
    values = {"hypothesis": HYPOTHESIS, "change": CHANGE, "metric": found["metric"], "channel_id": channel_id}
    async with session.begin_nested():  # a failed write leaves nothing behind
        record = await experiments.create(session, motion, None, values)
    found["experiment_id"] = str(record.id)
    return found
