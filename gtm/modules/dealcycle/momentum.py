"""Keeping deals moving (spec 33.4): the daily watch rules, a momentum status that's right even before an agent has read the deal, and a run only for deals with something due."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.dealcycle import store
from gtm.modules.dealcycle.models import CommitmentRecord, DealStateRecord, MeetingStateRecord
from gtm.modules.dealcycle.vocabulary import (
    DAILY_WATCH_HOUR, LEGAL_STUCK_BUSINESS_DAYS, NO_ACTIVITY_SLOWING_DAYS, NO_ACTIVITY_STALLED_DAYS, NO_BUYER_BY_DAY, ON_TRACK, OPEN, SLOWING, STALLED, WATCH, WATCH_COMMITMENT_HOURS, WATCH_JUST_ENDED_HOURS, WATCH_MEETING_SOON_HOURS,
    WATCH_QUIET_DAYS, WATCH_TIMEZONE,
)  # fmt: skip
from gtm.modules.deals import stages as pipeline_settings
from gtm.modules.deals.models import DealContactRecord, DealRecord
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
    if quiet >= NO_ACTIVITY_STALLED_DAYS or len(flags) >= 4:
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


async def _read_one(session: AsyncSession, deal: DealRecord, state: DealStateRecord, now: datetime) -> None:
    next_meeting = await session.scalar(select(MeetingStateRecord.meeting_id).where(MeetingStateRecord.deal_id == deal.id, MeetingStateRecord.scheduled_at > now).limit(1))
    first_meeting = await session.scalar(select(func.min(MeetingStateRecord.scheduled_at)).where(MeetingStateRecord.deal_id == deal.id, MeetingStateRecord.scheduled_at <= now))
    roles = (await session.scalars(select(ProspectRecord.buying_role).join(DealContactRecord, DealContactRecord.contact_id == ProspectRecord.id).where(DealContactRecord.deal_id == deal.id))).all()
    overdue = await session.scalar(select(func.count()).select_from(CommitmentRecord).where(CommitmentRecord.deal_id == deal.id, CommitmentRecord.status == OPEN, CommitmentRecord.due_at < now)) or 0
    assessment: dict[str, Any] = state.assessment or {}
    flags, status = rules(
        last_activity=deal.last_activity_at, created_at=deal.created_at, stage=deal.stage, stage_since=deal.stage_entered_at, close_date=deal.close_date_est, next_step_due=deal.next_step_due_at, next_meeting=bool(next_meeting),
        first_meeting=first_meeting, has_buyer=any(role in BUYER_ROLES for role in roles), overdue_commitments=overdue, competitor=bool(assessment.get("competitors")), now=now,
    )  # fmt: skip
    state.watch_flags = flags
    # What an agent said today with a reason stands.
    if state.momentum_reason and state.momentum_at and now - state.momentum_at < timedelta(hours=AGENT_READ_HOURS):
        return
    if state.momentum != status:
        state.momentum, state.momentum_at = status, now
    state.momentum_reason = None


async def active_deals(session: AsyncSession) -> list[DealRecord]:
    pipeline = await pipeline_settings.load(session)
    active = [stage.id for stage in pipeline.stages if stage.group == "active"]
    return list((await session.scalars(select(DealRecord).where(DealRecord.deleted_at.is_(None), DealRecord.stage.in_(active), DealRecord.pipeline_type == "deal"))).all())


async def daily_watch(session: AsyncSession, now: datetime) -> dict[str, int]:
    """Once a day from 06:00 PT: the rules for every open deal, which cost nothing, and a run only where something's due and has changed since the last one."""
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
    for deal in await active_deals(session):
        state = await store.state_of(session, deal.id)
        await _read_one(session, deal, state, now)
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
