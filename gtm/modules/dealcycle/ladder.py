"""Reminders and escalation (spec 33.8): 24 hours, day 3 and day 5 to the AE, day 7 to John, day 10 to Rakesh. Any action on the item resets its clock."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.dealcycle import momentum, set_aside, store, tell
from gtm.modules.dealcycle.models import CommitmentRecord, DealDocumentRecord, DealDraftRecord, DealStateRecord, MeetingStateRecord, ReminderRecord
from gtm.modules.dealcycle.vocabulary import (
    AE_STEPS, BELL_NUDGE, DOC_READY, ITEM_COMMITMENT, ITEM_DRAFT, ITEM_LABELS, ITEM_NOTES, ITEM_QUALIFIED, ITEM_TAG, LADDER_TAGS, MISSING, OPEN, OPEN_DRAFTS, PROSPECT,
)  # fmt: skip
from gtm.modules.deals.models import DealRecord
from gtm.modules.meetings.work import hidden_ids, hold_ids
from gtm.platform.types import utc_now_naive

_r = ReminderRecord
GONE = "deal_gone"   # the deal is deleted, or is not one this pass can see: nothing to chase
PRE_MEETING_KEYS = ("deal.intro_email", "deal.thanks_answers", "deal.followup_not_accepted", "deal.followup_accepted", "deal.reschedule_confirm", "deal.reschedule_options", "deal.cancelled")


async def touch(session: AsyncSession, item_type: str, item_id: str, now: datetime) -> None:
    """Someone did something about it, so its clock starts again."""
    row = await session.scalar(select(_r).where(_r.item_type == item_type, _r.item_id == item_id, _r.resolved_at.is_(None)))
    if row is not None:
        row.clock_from, row.steps_sent = now, []


async def resolve(session: AsyncSession, item_type: str, item_id: str, now: datetime) -> None:
    row = await session.scalar(select(_r).where(_r.item_type == item_type, _r.item_id == item_id, _r.resolved_at.is_(None)))
    if row is not None:
        row.resolved_at = now


async def _open_items(session: AsyncSession, now: datetime | None = None) -> dict[tuple[str, str], dict[str, Any]]:
    """What's waiting on someone right now, with when its clock started."""
    items: dict[tuple[str, str], dict[str, Any]] = {}
    now = now or utc_now_naive()
    # A snoozed card has no clock while it sleeps (its reminder is closed by sync), and starts one fresh on the day it wakes: one reminder, never a backlog (10 Nov 2026).
    for row in (await session.scalars(select(DealDraftRecord).where(DealDraftRecord.status.in_(OPEN_DRAFTS), set_aside.awake(DealDraftRecord, now)))).all():
        items[(ITEM_DRAFT, str(row.id))] = {"deal_id": row.deal_id, "label": f"Draft waiting: {row.subject or row.prompt_key}", "pre": row.prompt_key in PRE_MEETING_KEYS, "from": max(row.updated_at, row.snoozed_until or row.updated_at)}
    for row in (await session.scalars(select(DealDocumentRecord).where(DealDocumentRecord.status == DOC_READY, set_aside.awake(DealDocumentRecord, now)))).all():
        items[(ITEM_DRAFT, str(row.id))] = {"deal_id": row.deal_id, "label": f"Document waiting: {row.title}", "pre": False, "from": max(row.updated_at, row.snoozed_until or row.updated_at)}
    for row in (await session.scalars(select(DealStateRecord).where(DealStateRecord.qualified_status == "pending"))).all():
        items[(ITEM_QUALIFIED, str(row.deal_id))] = {"deal_id": row.deal_id, "label": ITEM_LABELS[ITEM_QUALIFIED], "pre": False, "from": row.updated_at}
    for row in (await session.scalars(select(MeetingStateRecord).where(MeetingStateRecord.notes_state == MISSING, MeetingStateRecord.meeting_id.not_in(hidden_ids()), MeetingStateRecord.meeting_id.not_in(hold_ids())))).all():
        items[(ITEM_NOTES, str(row.meeting_id))] = {"deal_id": row.deal_id, "label": ITEM_LABELS[ITEM_NOTES], "pre": False, "from": row.ends_at}
    return items


async def sync(session: AsyncSession, now: datetime) -> int:
    """Start a clock for anything new, and stop it for anything that's gone."""
    items = await _open_items(session, now)
    for row in (await session.scalars(select(CommitmentRecord).where(CommitmentRecord.status == OPEN, CommitmentRecord.due_at.is_not(None), CommitmentRecord.due_at < now))).all():
        side = "They" if row.owner_side == PROSPECT else "We"
        items[(ITEM_COMMITMENT, str(row.id))] = {"deal_id": row.deal_id, "label": f"{side} said: {row.text}", "pre": False, "from": row.due_at}
    for deal_id, reading in (await momentum.live(session, now)).items():
        label = LADDER_TAGS.get(momentum.tag_of(reading))
        if label:
            items[(ITEM_TAG, str(deal_id))] = {"deal_id": deal_id, "label": label, "pre": False, "from": now}
    # Only a deal this pass can see and that is not deleted has a clock. A waiting draft on a partner deal or a deleted one used to get a reminder here
    # and have it resolved by fire() in the same pass, every tick (about 14,000 rows a day, 4 Nov on).
    wanted = {item["deal_id"] for item in items.values()}
    live = set((await session.scalars(select(DealRecord.id).where(DealRecord.id.in_(wanted), DealRecord.deleted_at.is_(None)))).all()) if wanted else set()
    items = {key: item for key, item in items.items() if item["deal_id"] in live}
    current = {(row.item_type, row.item_id): row for row in (await session.scalars(select(_r).where(_r.resolved_at.is_(None)))).all()}
    for key, row in current.items():
        if key not in items:
            row.resolved_at = now
            if row.deal_id not in live and row.resolved_reason is None:
                row.resolved_reason = GONE
    made = 0
    for key, item in items.items():
        if key in current:
            current[key].label = item["label"][:500]
            continue
        await session.execute(insert(_r).values(deal_id=item["deal_id"], item_type=key[0], item_id=key[1], label=item["label"][:500], pre_meeting=item["pre"], clock_from=item["from"], steps_sent=[], created_at=now).on_conflict_do_nothing())
        made += 1
    await session.commit()
    return made


def _due_step(days: int, ladder: list[int], sent: int) -> int | None:
    """The furthest step that's due and not sent. Coming back from a long gap, it doesn't send every step at once."""
    due = None
    for index, day in enumerate(ladder):
        if days >= day and index >= sent:
            due = index
    return due


async def _last_activity(deal: DealRecord) -> str:
    return deal.last_activity_at.strftime("%d %b %Y") if deal.last_activity_at else "none on record"


async def fire(session: AsyncSession, now: datetime) -> int:
    settings = await store.settings_of(session)
    ladder = list(settings.ladder or [])
    sent = 0
    for row in (await session.scalars(select(_r).where(_r.resolved_at.is_(None)))).all():
        days = store.business_days_between(row.clock_from, now)
        step = _due_step(days, ladder, len(row.steps_sent or []))
        if step is None:
            continue
        deal = await session.get(DealRecord, row.deal_id)
        if deal is None or deal.deleted_at is not None:
            row.resolved_at, row.resolved_reason = now, GONE
            continue
        dedupe = f"ladder:{row.id}:{step}:{row.clock_from:%Y%m%d%H%M}"
        history = ", ".join(f"day {item['day']} to {item['who']}" for item in row.steps_sent or []) or "none"
        pending = f"{row.label}\nLast activity: {await _last_activity(deal)}\nReminders so far: {history}"
        if step < AE_STEPS:
            who = "AE"
            await tell.nudge(session, deal.assigned_to_id, BELL_NUDGE, f"{row.label} ({deal.name})", f"Waiting {days} business days.", deal, now, dedupe=dedupe)
            if row.pre_meeting and deal.sdr_id and deal.sdr_id != deal.assigned_to_id:
                await tell.nudge(session, deal.sdr_id, BELL_NUDGE, f"{row.label} ({deal.name})", f"Waiting {days} business days.", deal, now, dedupe=f"{dedupe}:sdr")
        elif step == AE_STEPS:
            who = "John"
            await tell.escalate(session, settings.john_email, deal, f"{deal.name}\n{pending}", now, dedupe=dedupe)
        else:
            who = "Rakesh"
            await tell.escalate(session, settings.rakesh_email, deal, f"{deal.name}\n{pending}\nThe delay so far is {days} business days, and John was told.", now, dedupe=dedupe)
        row.steps_sent = [*(row.steps_sent or []), *[{"step": index, "day": ladder[index], "who": who if index == step else "skipped", "at": now.isoformat()} for index in range(len(row.steps_sent or []), step + 1)]]
        sent += 1
    await session.commit()
    return sent
