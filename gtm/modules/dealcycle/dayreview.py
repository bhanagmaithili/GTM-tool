"""The day review (spec 33.4): one page and one morning email for Rakesh and John, of what needs a push."""
from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import DateTime, String, Text, column, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.dealcycle import momentum, set_aside, store, tell
from gtm.modules.dealcycle.models import CommitmentRecord, DealDocumentRecord, DealDraftRecord, DealStateRecord, ReminderRecord
from gtm.modules.dealcycle.schemas import DayReview, ReviewDeal, ReviewItem
from gtm.modules.dealcycle.vocabulary import AE_STEPS, BELL_ANSWERED, BELL_UPDATE, DOC_READY, DRAFT_WAITING_HOURS, OPEN, OPEN_DRAFTS, REVIEW_TAGS
from gtm.modules.deals import owners, stages as pipeline_settings
from gtm.modules.deals.models import DealRecord
from gtm.modules.notifications.events import crm_url
from gtm.platform.auth import Actor
from gtm.platform import workspace
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef

_activities = table(
    "activities", column("id", UUID(as_uuid=True)), column("deal_id", UUID(as_uuid=True)), column("type", String), column("source", String), column("content", Text),
    column("created_by_id", UUID(as_uuid=True)), column("created_at", DateTime),
)  # fmt: skip
NEXT_STEP_SAVED = "Next step updated"
ANSWER_CHARS = 300


async def can_view(session: AsyncSession, actor: Actor) -> bool:
    settings = await store.settings_of(session)
    return actor.is_admin or actor.email.lower() in {(settings.john_email or "").lower(), (settings.rakesh_email or "").lower()}


async def build(session: AsyncSession, now: datetime) -> DayReview:
    pipeline = await pipeline_settings.load(session)
    live = {deal.id: deal for deal in (await session.scalars(select(DealRecord).where(DealRecord.deleted_at.is_(None)))).all()}
    held = {deal.assigned_to_id for deal in live.values() if deal.assigned_to_id}
    # Someone who's left owns nothing: asking them would reach nobody (spec 45.2).
    names = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(held), UserRecord.is_active.is_(True)))).tuples().all()) if held else {}

    def owner(deal: DealRecord) -> PersonRef | None:
        return PersonRef(id=deal.assigned_to_id, name=names[deal.assigned_to_id]) if deal.assigned_to_id in names else None

    def item(deal: DealRecord, text: str, since: datetime | None) -> ReviewItem:
        return ReviewItem(deal_id=deal.id, deal_name=deal.name, owner=owner(deal), text=text, since=since, days=store.business_days_between(since, now) if since else 0)

    readings = await momentum.live(session, now, list(live.values()))
    listed = {deal_id: reading for deal_id, reading in readings.items() if momentum.tag_of(reading) in REVIEW_TAGS}
    states = {row.deal_id: row for row in (await session.scalars(select(DealStateRecord).where(DealStateRecord.deal_id.in_(list(listed))))).all()}
    deals = [
        ReviewDeal(deal_id=deal_id, deal_name=live[deal_id].name, stage_label=pipeline.label(live[deal_id].stage), owner=owner(live[deal_id]), engagement=reading.engagement, flags=reading.flags, note=states[deal_id].deal_note if deal_id in states else None, last_activity_at=reading.engagement.last_touch_at or live[deal_id].last_activity_at, update_asked_at=states[deal_id].update_asked_at if deal_id in states else None, update_answered_at=states[deal_id].update_answered_at if deal_id in states else None, update_answer=states[deal_id].update_answer if deal_id in states else None)
        for deal_id, reading in listed.items()
    ]  # fmt: skip
    deals.sort(key=lambda row: (REVIEW_TAGS.index(row.engagement.state), row.deal_name))
    escalations = [
        item(live[row.deal_id], f"{row.label} ({(row.steps_sent or [{}])[-1].get('who', '')} told)", row.clock_from)
        for row in (await session.scalars(select(ReminderRecord).where(ReminderRecord.resolved_at.is_(None)))).all() if row.deal_id in live and len(row.steps_sent or []) > AE_STEPS
    ]  # fmt: skip
    commitments = [
        item(live[row.deal_id], row.text, row.due_at)
        for row in (await session.scalars(select(CommitmentRecord).where(CommitmentRecord.status == OPEN, CommitmentRecord.due_at < now))).all() if row.deal_id in live
    ]  # fmt: skip
    decisions = [
        item(live[row.deal_id], "Qualified or not, after the demo", row.qualified_due_at)
        for row in (await session.scalars(select(DealStateRecord).where(DealStateRecord.qualified_status == "pending"))).all() if row.deal_id in live
    ]  # fmt: skip
    old = now - timedelta(hours=DRAFT_WAITING_HOURS)
    drafts = [
        item(live[row.deal_id], row.subject or row.prompt_key, row.updated_at)
        for row in (await session.scalars(select(DealDraftRecord).where(DealDraftRecord.status.in_(OPEN_DRAFTS), set_aside.awake(DealDraftRecord, now), DealDraftRecord.updated_at < old))).all() if row.deal_id in live
    ]  # fmt: skip
    drafts += [
        item(live[row.deal_id], row.title, row.updated_at)
        for row in (await session.scalars(select(DealDocumentRecord).where(DealDocumentRecord.status == DOC_READY, set_aside.awake(DealDocumentRecord, now), DealDocumentRecord.updated_at < old))).all() if row.deal_id in live
    ]  # fmt: skip
    no_owner = sorted(
        (item(deal, owners.NO_OWNER, deal.created_at) for deal in live.values() if deal.pipeline_type == "deal" and owners.live(deal.stage) and owner(deal) is None),
        key=lambda row: row.deal_name.lower(),
    )  # fmt: skip
    return DayReview(deals=deals, escalations=escalations, commitments=commitments, decisions=decisions, drafts=drafts, no_owner=no_owner, owner_choices=await owner_choices(session))


async def owner_choices(session: AsyncSession) -> list[PersonRef]:
    """Who can take a deal, AEs first."""
    rows = (await session.execute(select(UserRecord.id, UserRecord.name, UserRecord.role).where(UserRecord.is_active.is_(True), UserRecord.role.in_(owners.AE_ROLES)))).all()
    return [PersonRef(id=row.id, name=row.name) for row in sorted(rows, key=lambda row: (row.role not in ("ae", "sales_head"), row.name.lower()))]


async def set_owner(session: AsyncSession, actor: Actor, deal_id: uuid.UUID, user_id: uuid.UUID, now: datetime) -> None:
    """Set owner, on a deal that has none. One that has someone stays theirs."""
    if not await can_view(session, actor):
        raise Forbidden("Only Rakesh, John and admins can set an owner from here.")
    deal = await session.get(DealRecord, deal_id)
    if deal is None or deal.deleted_at is not None:
        raise NotFound("That deal isn't there any more.")
    if deal.assigned_to_id in await owners.present(session, [deal.assigned_to_id]):
        raise Conflict("This deal has an owner now. Change it on the deal.")
    person = await session.get(UserRecord, user_id)
    if person is None or not person.is_active or person.role not in owners.AE_ROLES:
        raise Unprocessable("Pick someone on the team.")
    deal.assigned_to_id, deal.updated_at = person.id, now
    await session.execute(_activities.insert().values(id=uuid.uuid4(), deal_id=deal.id, type="field_change", source="system", content=f"Owner set to {person.name}", created_by_id=actor.user_id, created_at=now))
    # A deal and its account have the same AE (spec 45.5).
    await owners.account_takes(session, deal, person, now, actor.user_id)
    await session.commit()


def digest(review: DayReview) -> tuple[int, str]:
    """The morning email. Nothing to say, no email."""
    lines: list[str] = []
    for tag in REVIEW_TAGS:
        rows = [row for row in review.deals if row.engagement.state == tag]
        if rows:
            lines.append(f"{rows[0].engagement.label}:")
            lines += [f"- {row.deal_name} ({row.owner.name if row.owner else 'no AE'}): {'; '.join(row.flags) or row.engagement.reason}" for row in rows]
    for title, rows in (("Live deals with no owner", review.no_owner), ("Escalations open", review.escalations), ("Overdue commitments", review.commitments), ("Qualified decisions pending", review.decisions), ("Drafts waiting over 24 hours", review.drafts)):
        if rows:
            lines.append(f"{title}:")
            lines += [f"- {row.deal_name}: {row.text}" for row in rows]
    count = len(review.deals) + len(review.no_owner) + len(review.escalations) + len(review.commitments) + len(review.decisions) + len(review.drafts)
    return count, "\n".join(lines)


async def partnerships_digest(session: AsyncSession, now: datetime) -> tuple[int, str]:
    """The Partnerships workspace's part of the morning email: the same review over partner deals only. The session goes back to Sales after."""
    workspace.scope(session, workspace.PARTNER)
    try:
        return digest(await build(session, now))
    finally:
        workspace.scope(session, workspace.SALES)


async def ask_for_update(session: AsyncSession, actor: Actor, deal_id: uuid.UUID, now: datetime) -> None:
    if not await can_view(session, actor):
        raise Forbidden("Only Rakesh, John and admins can ask from here.")
    deal = await session.get(DealRecord, deal_id)
    if deal is None or deal.deleted_at is not None:
        raise NotFound("That deal isn't there any more.")
    if deal.assigned_to_id not in await owners.present(session, [deal.assigned_to_id]):
        raise Unprocessable(f"{owners.NO_OWNER}, so there's nobody to ask. Set an owner first.")
    await tell.nudge(session, deal.assigned_to_id, BELL_UPDATE, f"{actor.name} asked for an update on {deal.name}", f"Add a note or a next step on the deal: {crm_url(f'/deals/{deal.id}')}", deal, now, dedupe=f"update-asked:{deal.id}:{now:%Y%m%d%H%M}")
    state = await store.state_of(session, deal.id)
    state.update_asked_at, state.update_asked_by_id, state.update_answered_at, state.update_answer = now, actor.user_id, None, None
    await session.commit()


async def log_next_step(session: AsyncSession, deal: DealRecord, user_id: uuid.UUID, now: datetime) -> None:
    """A next step accepted from a suggestion goes in the deal's log like any other, which is how we know who wrote it."""
    await session.execute(_activities.insert().values(id=uuid.uuid4(), deal_id=deal.id, type="field_change", source="system", content=f"{NEXT_STEP_SAVED}: {deal.next_step}", created_by_id=user_id, created_at=now))


def _answer(deal: DealRecord, asked: datetime, written: list[Any]) -> tuple[str, datetime] | None:
    """The owner's latest next step, or else their note. Anyone else's, the asker's above all, doesn't answer it."""
    later = [row for row in written if row.created_at > asked]
    steps = [row for row in later if row.type == "field_change" and NEXT_STEP_SAVED in (row.content or "")]
    if steps and steps[-1].created_by_id == deal.assigned_to_id and deal.next_step:
        return deal.next_step, steps[-1].created_at
    note = next((row for row in later if row.type == "comment" and row.created_by_id == deal.assigned_to_id and row.content), None)
    return (note.content, note.created_at) if note else None


async def scan_answers(session: AsyncSession, now: datetime) -> int:
    """Whoever asked hears when the owner has written, wherever they wrote it. Their own ask stops waiting on their My Day too. An ask from before we kept who asked has no one to tell."""
    waiting = (await session.execute(
        select(DealStateRecord, DealRecord).join(DealRecord, DealRecord.id == DealStateRecord.deal_id)
        .where(DealStateRecord.update_asked_by_id.is_not(None), DealStateRecord.update_answered_at.is_(None), DealRecord.deleted_at.is_(None), DealRecord.assigned_to_id.is_not(None))
    )).tuples().all()  # fmt: skip
    if not waiting:
        return 0
    rows = await session.execute(
        select(_activities.c.deal_id, _activities.c.type, _activities.c.content, _activities.c.created_by_id, _activities.c.created_at)
        .where(_activities.c.deal_id.in_([deal.id for _, deal in waiting]), _activities.c.type.in_(("comment", "field_change")), _activities.c.created_at > min(state.update_asked_at for state, _ in waiting))
        .order_by(_activities.c.created_at)
    )  # fmt: skip
    written: dict[uuid.UUID, list[Any]] = defaultdict(list)
    for row in rows:
        written[row.deal_id].append(row)
    answered = 0
    for state, deal in waiting:
        found = _answer(deal, state.update_asked_at, written[deal.id])
        if found is None:
            continue
        state.update_answer, state.update_answered_at = " ".join(found[0].split())[:ANSWER_CHARS], found[1]
        await tell.clear_bells(session, f"update-asked:{deal.id}:", now)
        if state.update_asked_by_id != deal.assigned_to_id:
            who = await session.scalar(select(UserRecord.name).where(UserRecord.id == deal.assigned_to_id))
            await tell.bell(session, state.update_asked_by_id, BELL_ANSWERED, f"{who} answered on {deal.name}: {state.update_answer}", f"Open the deal: {crm_url(f'/deals/{deal.id}')}", deal.id, now, dedupe=f"update-answered:{deal.id}:{state.update_asked_at:%Y%m%d%H%M}")
        answered += 1
    return answered
