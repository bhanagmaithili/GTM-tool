"""Keeping deals moving (spec 33.4): what's worth checking on a deal and its tag, worked out when they're asked for, and a daily run only for deals with something due. The momentum status stays underneath for the reminder ladder and the daily run; no screen shows it."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.dealcycle import store
from gtm.modules.dealcycle.models import CommitmentRecord, DealStateRecord, MeetingStateRecord
from gtm.modules.dealcycle.vocabulary import (
    DAILY_WATCH_HOUR, LEGAL_STUCK_BUSINESS_DAYS, NO_ACTIVITY_SLOWING_DAYS, NO_ACTIVITY_STALLED_DAYS, NO_BUYER_BY_DAY, NO_MOMENTUM_STAGES, ON_TRACK, OPEN, PUSH_TAGS, SLOWING, STALLED, WATCH, WATCH_COMMITMENT_HOURS, WATCH_JUST_ENDED_HOURS, WATCH_MEETING_SOON_HOURS,
    WATCH_QUIET_DAYS, WATCH_TIMEZONE,
)  # fmt: skip
from gtm.modules.deals import stages as pipeline_settings
from gtm.modules.deals.models import DealContactRecord, DealRecord
from gtm.modules.engagement import service as engagement
from gtm.modules.engagement.schemas import EngagementBrief
from gtm.modules.meetings.repo import meetings
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform.clock import zone_for

LEGAL_STAGES = ("msa_review", "commercial_negotiation")
BUYER_ROLES = ("economic_buyer", "buyer", "decision_maker")
AGENT_READ_HOURS = 24
MEETING_LENGTH = timedelta(hours=1)


def rules(*, last_activity: datetime | None, created_at: datetime | None, stage: str, stage_since: datetime | None, close_date: date | None, next_step_due: datetime | None, next_meeting: bool, first_meeting: datetime | None, has_buyer: bool, overdue_commitments: int, competitor: bool, now: datetime) -> tuple[list[str], str]:
    """What's wrong with this deal today, and what that adds up to. The agent can overrule it with a reason."""
    flags: list[str] = []
    quiet = (now - (last_activity or created_at or now)).days
    if quiet >= NO_ACTIVITY_SLOWING_DAYS:
        flags.append(f"No activity for {quiet} days")
    if not next_meeting:
        flags.append("No next meeting booked")
    if first_meeting is not None and not has_buyer and (now - first_meeting).days >= NO_BUYER_BY_DAY:
        flags.append(f"No economic buyer identified {(now - first_meeting).days} days after the first meeting")
    if competitor:
        flags.append("A competitor was mentioned")
    if stage in LEGAL_STAGES and stage_since is not None and store.business_days_between(stage_since, now) > LEGAL_STUCK_BUSINESS_DAYS:
        flags.append("Legal or security has been stuck for over 10 business days")
    if next_step_due is not None and next_step_due < now:
        flags.append("The next step is overdue")
    if overdue_commitments:
        flags.append(f"{overdue_commitments} overdue {'commitment' if overdue_commitments == 1 else 'commitments'}")
    if close_date is not None and close_date < now.date():
        flags.append("The close date has passed")
    # Stalled means one thing: nobody has touched this for two weeks and nothing's booked. That's what starts its reminders.
    if quiet >= NO_ACTIVITY_STALLED_DAYS and not next_meeting:
        return flags, STALLED
    serious = quiet >= NO_ACTIVITY_SLOWING_DAYS or overdue_commitments or (close_date is not None and close_date < now.date()) or (next_step_due is not None and next_step_due < now)
    return flags, SLOWING if serious or len(flags) >= 2 else ON_TRACK


def due_reasons(*, last_activity: datetime | None, created_at: datetime | None, stage_since: datetime | None, stall_limit: int | None, meeting_times: list[tuple[Any, datetime, datetime | None]], commitments_due: list[Any], now: datetime) -> list[str]:
    """Why a deal is worth a run today. Each carries what it's about, so a new meeting or a new commitment counts as a change."""
    reasons: list[str] = []
    if (now - (last_activity or created_at or now)).days >= WATCH_QUIET_DAYS:
        reasons.append("no_activity")
    for meeting_id, start, end in meeting_times:
        finish = end or start + MEETING_LENGTH
        if now < start <= now + timedelta(hours=WATCH_MEETING_SOON_HOURS):
            reasons.append(f"meeting_soon:{meeting_id}")
        elif now - timedelta(hours=WATCH_JUST_ENDED_HOURS) <= finish <= now:
            reasons.append(f"meeting_ended:{meeting_id}")
    reasons += [f"commitment_due:{commitment_id}" for commitment_id in commitments_due]
    if stall_limit is not None and stage_since is not None and store.business_days_between(stage_since, now) > stall_limit:
        reasons.append("stage_stuck")
    return sorted(reasons)


async def _what_is_coming(session: AsyncSession, now: datetime) -> tuple[dict[Any, list[tuple[Any, datetime, datetime | None]]], dict[Any, list[Any]]]:
    """Every deal's meetings around today and its commitments due, read once rather than per deal."""
    m = meetings.c
    around: dict[Any, list[tuple[Any, datetime, datetime | None]]] = {}
    rows = await session.execute(select(m.deal_id, m.id, m.scheduled_at, m.ends_at).where(m.deal_id.is_not(None), m.status != "cancelled", m.scheduled_at > now - timedelta(days=2), m.scheduled_at <= now + timedelta(hours=WATCH_MEETING_SOON_HOURS)))
    for deal_id, meeting_id, start, end in rows.all():
        around.setdefault(deal_id, []).append((meeting_id, start, end))
    due: dict[Any, list[Any]] = {}
    rows = await session.execute(select(CommitmentRecord.deal_id, CommitmentRecord.id).where(CommitmentRecord.status == OPEN, CommitmentRecord.due_at <= now + timedelta(hours=WATCH_COMMITMENT_HOURS)))
    for deal_id, commitment_id in rows.all():
        due.setdefault(deal_id, []).append(commitment_id)
    return around, due


@dataclass(frozen=True)
class Reading:
    momentum: str
    flags: list[str]
    reason: str | None = None
    engagement: EngagementBrief | None = None


def needs_a_push(reading: Reading) -> bool:
    return bool(reading.engagement and reading.engagement.state in PUSH_TAGS)


async def live(session: AsyncSession, now: datetime, deals: list[DealRecord] | None = None) -> dict[uuid.UUID, Reading]:
    """Every tracked deal as of now: its tag, its flags and its momentum, all from the touches and meetings the card's tag reads, so they can't disagree. An agent's read of its momentum, with a reason, stands for a day."""
    deals = await active_deals(session) if deals is None else deals
    pipeline = await pipeline_settings.load(session)
    tracked = {stage.id for stage in pipeline.stages if stage.group == "active"} - set(NO_MOMENTUM_STAGES)
    watched = [deal for deal in deals if deal.stage in tracked and deal.pipeline_type == "deal" and deal.deleted_at is None]
    ids = [deal.id for deal in watched]
    found: dict[uuid.UUID, Reading] = {deal.id: Reading(ON_TRACK, []) for deal in deals}
    if not ids:
        return found
    summaries = await engagement.board(session, ids, now)
    states = {row.deal_id: row for row in (await session.scalars(select(DealStateRecord).where(DealStateRecord.deal_id.in_(ids)))).all()}
    firsts = dict((await session.execute(select(MeetingStateRecord.deal_id, func.min(MeetingStateRecord.scheduled_at)).where(MeetingStateRecord.deal_id.in_(ids), MeetingStateRecord.scheduled_at <= now).group_by(MeetingStateRecord.deal_id))).tuples().all())
    buyers = set((await session.scalars(select(DealContactRecord.deal_id).join(ProspectRecord, DealContactRecord.contact_id == ProspectRecord.id).where(DealContactRecord.deal_id.in_(ids), ProspectRecord.buying_role.in_(BUYER_ROLES)))).all())
    overdue = dict((await session.execute(select(CommitmentRecord.deal_id, func.count()).where(CommitmentRecord.deal_id.in_(ids), CommitmentRecord.status == OPEN, CommitmentRecord.due_at < now).group_by(CommitmentRecord.deal_id))).tuples().all())
    for deal in watched:
        summary, brief = summaries[deal.id]
        touches = [at for at in (deal.last_activity_at, summary.last_rep.at if summary.last_rep else None, summary.last_client.at if summary.last_client else None) if at]
        state = states.get(deal.id)
        flags, status = rules(
            last_activity=max(touches, default=None), created_at=deal.created_at, stage=deal.stage, stage_since=deal.stage_entered_at, close_date=deal.close_date, next_step_due=deal.next_step_due_at, next_meeting=summary.next_meeting is not None,
            first_meeting=firsts.get(deal.id), has_buyer=deal.id in buyers, overdue_commitments=overdue.get(deal.id, 0), competitor=bool(((state.assessment if state else None) or {}).get("competitors")), now=now,
        )  # fmt: skip
        agent_said = state is not None and state.momentum_reason and state.momentum_at and now - state.momentum_at < timedelta(hours=AGENT_READ_HOURS)
        found[deal.id] = Reading(state.momentum, flags, state.momentum_reason, brief) if agent_said else Reading(status, flags, None, brief)
    return found


def _keep(state: DealStateRecord, reading: Reading, now: datetime) -> None:
    """What the daily run compares against. What's shown is always worked out afresh."""
    state.watch_flags = reading.flags
    if reading.reason:
        return
    if state.momentum != reading.momentum:
        state.momentum, state.momentum_at = reading.momentum, now
    state.momentum_reason = None


async def active_deals(session: AsyncSession) -> list[DealRecord]:
    pipeline = await pipeline_settings.load(session)
    active = [stage.id for stage in pipeline.stages if stage.group == "active"]
    return list((await session.scalars(select(DealRecord).where(DealRecord.deleted_at.is_(None), DealRecord.stage.in_(active), DealRecord.pipeline_type == "deal"))).all())


async def daily_watch(session: AsyncSession, now: datetime) -> dict[str, int]:
    """Once a day from 06:00 PT: a run only where something's due and has changed since the last one. Runs cost credits, so this stays daily."""
    settings = await store.settings_of(session)
    local = now.replace(tzinfo=timezone.utc).astimezone(zone_for(WATCH_TIMEZONE))
    today = local.date()
    if settings.last_watch_on == today or local.hour < DAILY_WATCH_HOUR:
        await session.commit()
        return {"watched": 0, "due": 0, "runs": 0}
    settings.last_watch_on = today
    pipeline = await pipeline_settings.load(session)
    around, commitments_due = await _what_is_coming(session, now)
    watched = due = runs = 0
    deals = await active_deals(session)
    readings = await live(session, now, deals)
    for deal in deals:
        state = await store.state_of(session, deal.id)
        _keep(state, readings[deal.id], now)
        watched += 1
        reasons = due_reasons(
            last_activity=deal.last_activity_at, created_at=deal.created_at, stage_since=deal.stage_entered_at, stall_limit=LEGAL_STUCK_BUSINESS_DAYS if deal.stage in LEGAL_STAGES else pipeline.stall_threshold(deal.stage),
            meeting_times=around.get(deal.id, []), commitments_due=commitments_due.get(deal.id, []), now=now,
        )  # fmt: skip
        if not reasons:
            continue
        due += 1
        key = "|".join([*reasons, str(deal.last_activity_at), deal.stage, state.momentum])
        # It's kept when the run finishes, so one that failed is tried again tomorrow.
        if key != state.watched_key and await store.queue_run(session, deal, WATCH, now, extra={"watch_key": key, "watch_reasons": reasons}) is not None:
            runs += 1
    await session.commit()
    return {"watched": watched, "due": due, "runs": runs}
