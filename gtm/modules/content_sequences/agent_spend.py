"""The new-flow agent spend cap: no REAL Studio agent is called from a new-flow run unless an admin has given it a daily budget (Reqs, 22 Nov 2026).

The cap is "New-flow agent spend cap (USD per day)", DEFAULT 0 = no real agent call is allowed. It lives in the ONE existing Marketing settings map under the key ``content_agent_spend_cap`` (the event_sweeps map: no
table, no migration) as ``{"daily_usd": <number>}``; an admin sets it on the Channel types screen (Limits block). The check runs on the server, inside ``agent.build`` just before the call goes to Studio, so it covers
EVERY real call a new-flow run makes (a draft, a redraft, a re-check, a package). Nothing here sends, posts or spends.

What counts: a Studio run started today (IST day) by a content run whose channel has the new flow ON. The in-CRM stub agent ("stub (test)", slot ``marketing.agent.stub``) is never counted and never refused.
Cost per run: the dollar figure Studio sent in the run's usage when there is one (``cost_usd`` / ``total_cost_usd``), otherwise a CONSERVATIVE per-run ESTIMATE (``DEFAULT_ESTIMATE_USD``, overridable in the same JSON
as ``estimate_usd``; Studio does not record dollars per content run today). A run is refused when what is already counted today PLUS the estimate for this one would pass the cap (so the cap is a ceiling).
A second real run on a channel that already has one running is refused too (one in flight per channel). A refused run never calls Studio and is never retried: its step lands in "Needs attention" (S0) with the reason.
Old runs (channel flow OFF) are untouched.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content_sequences import agent_binding, run_steps, run_template
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.modules.sourcing.settings import load as load_settings

KEY = "content_agent_spend_cap"
DEFAULT_CAP_USD = 0.0
DEFAULT_ESTIMATE_USD = 0.50
CAP_MAX = 10_000
REFUSED = "Daily agent spend cap reached"
BUSY = "Another agent run is already in progress on this channel"
STUB_SLOT = f"{agent_binding.SLOT_PREFIX}stub"
IST = ZoneInfo("Asia/Kolkata")


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def cap_problem(value: Any) -> str | None:
    """Why this is not a valid daily cap, in plain words; None when it is. ONE check, used by the admin route and the reader."""
    if not _number(value):
        return "The daily cap must be a number of US dollars."
    if value < 0:
        return "The daily cap cannot be below 0."
    if value > CAP_MAX:
        return f"The daily cap cannot be above ${CAP_MAX:,}."
    return None


def parse(raw: Any) -> tuple[float, float, bool]:
    """(cap, estimate per run, whether an admin set the cap) from the stored value; anything invalid keeps its default. Never raises."""
    stored = raw if isinstance(raw, dict) else {}
    cap = stored.get("daily_usd")
    est = stored.get("estimate_usd")
    has_cap = cap_problem(cap) is None
    return (round(float(cap), 2) if has_cap else DEFAULT_CAP_USD, float(est) if _number(est) and est > 0 else DEFAULT_ESTIMATE_USD, has_cap)


async def read(session: AsyncSession) -> tuple[float, float, bool]:
    return parse(((await load_settings(session)).event_sweeps or {}).get(KEY))


def day_bounds(now: datetime) -> tuple[datetime, datetime]:
    """The IST calendar day that holds ``now`` (naive UTC, as the run log stores it), as naive UTC bounds."""
    local = now.replace(tzinfo=timezone.utc).astimezone(IST)
    start = local.replace(hour=0, minute=0, second=0, microsecond=0)
    return start.astimezone(timezone.utc).replace(tzinfo=None), (start + timedelta(days=1)).astimezone(timezone.utc).replace(tzinfo=None)


def cost_of(row: StudioRunRecord, estimate: float) -> float:
    """Studio's own dollar figure for this run when it sent one, else the conservative estimate. A run that made no agent call costs nothing: Studio said agent_calls 0 (a fast refusal of the input), or it failed before anything was sent."""
    if (isinstance(row.usage, dict) and row.usage.get("agent_calls") == 0) or (row.status == "failed" and not row.execution_id and not row.usage):
        return 0.0
    for source in (row.usage, row.tokens_or_credits):
        if isinstance(source, dict):
            for name in ("cost_usd", "total_cost_usd"):
                if _number(source.get(name)) and source[name] >= 0:
                    return float(source[name])
    return estimate


async def _channel_of(session: AsyncSession, row: StudioRunRecord) -> tuple[str, str] | None:
    """(program, channel) of the content run behind a Studio run, only when that channel has the new flow ON; None otherwise (old runs and the gone)."""
    try:
        run = await session.get(Run, row.request["content_run_id"])
    except (KeyError, TypeError, ValueError):
        return None
    seq = (await run_template.of_run(session, run)).seq if run is not None else None
    return (seq.program, seq.channel) if seq is not None and await run_steps.new_flow_on(session, seq) else None


async def _real_rows(session: AsyncSession, *, exclude: Any, **where: Any) -> list[StudioRunRecord]:
    query = select(StudioRunRecord).where(StudioRunRecord.request["content_run_id"].astext.isnot(None), StudioRunRecord.job_slot != STUB_SLOT, StudioRunRecord.id != exclude)
    if "status" in where:
        query = query.where(StudioRunRecord.status == where["status"])
    if "since" in where:
        query = query.where(StudioRunRecord.started_at >= where["since"][0], StudioRunRecord.started_at < where["since"][1])
    return list((await session.scalars(query)).all())


async def spent_today(session: AsyncSession, now: datetime, estimate: float | None = None, *, exclude: Any = None) -> float:
    """What new-flow real agent runs started today (IST) are counted at, in US dollars."""
    estimate = (await read(session))[1] if estimate is None else estimate
    total = 0.0
    for row in await _real_rows(session, exclude=exclude, since=day_bounds(now)):
        if await _channel_of(session, row) is not None:  # only new-flow channels count against the cap
            total += cost_of(row, estimate)
    return round(total, 2)


async def _busy(session: AsyncSession, studio: StudioRunRecord, here: tuple[str, str]) -> bool:
    for row in await _real_rows(session, exclude=studio.id, status="running"):
        if await _channel_of(session, row) == here:
            return True
    return False


async def refuse(session: AsyncSession, studio: StudioRunRecord, run: Run, seq: Any, now: datetime) -> str | None:
    """Called by agent.build before a Studio call: the plain reason when this run must not start (it is then settled as failed, shown as Needs attention, and never retried), else None."""
    if studio.job_slot == STUB_SLOT or not await run_steps.new_flow_on(session, seq):
        return None
    cap, estimate, _ = await read(session)
    spent = await spent_today(session, now, estimate, exclude=studio.id)
    if spent + estimate > cap:
        why = f"{REFUSED} (${cap:,.2f} a day, ${spent:,.2f} counted today, about ${estimate:,.2f} a run). Nothing was sent to Studio; an admin can raise the cap on Channel types."
    elif await _busy(session, studio, (seq.program, seq.channel)):
        why = f"{BUSY}. Nothing was sent to Studio; try again when it has finished."
    else:
        return None
    from gtm.modules.content_sequences import agent  # lazy: agent imports this module

    await agent.finish(session, studio, status="failed", output=None, error=why, now=now)
    return why


async def refuse_named(session: AsyncSession, studio: StudioRunRecord, now: datetime) -> bool:
    """For the Studio tick: a NAMED agent's run (slot ``marketing.agent.<name>``, not the stub) is checked here, before anything is sent, because it does not pass through ``agent.build``. True when refused."""
    if not studio.job_slot.startswith(agent_binding.SLOT_PREFIX) or studio.job_slot == STUB_SLOT:
        return False
    try:
        run = await session.get(Run, studio.request["content_run_id"])
    except (KeyError, TypeError, ValueError):
        return False
    seq = (await run_template.of_run(session, run)).seq if run is not None else None
    return seq is not None and await refuse(session, studio, run, seq, now) is not None
