"""The day review (spec 33.4): one page and one morning email for Rakesh and John, of what needs a push."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.dealcycle import momentum, store, tell
from gtm.modules.dealcycle.models import CommitmentRecord, DealDocumentRecord, DealDraftRecord, DealStateRecord, ReminderRecord
from gtm.modules.dealcycle.schemas import DayReview, ReviewDeal, ReviewItem
from gtm.modules.dealcycle.vocabulary import AE_STEPS, BELL_UPDATE, DOC_READY, DRAFT_WAITING_HOURS, ON_TRACK, OPEN, OPEN_DRAFTS, SLOWING, STALLED
from gtm.modules.deals import stages as pipeline_settings
from gtm.modules.deals.models import DealRecord
from gtm.modules.notifications.events import crm_url
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef


async def can_view(session: AsyncSession, actor: Actor) -> bool:
    settings = await store.settings_of(session)
    return actor.is_admin or actor.email.lower() in {(settings.john_email or "").lower(), (settings.rakesh_email or "").lower()}


async def build(session: AsyncSession, now: datetime) -> DayReview:
    pipeline = await pipeline_settings.load(session)
    live = {deal.id: deal for deal in (await session.scalars(select(DealRecord).where(DealRecord.deleted_at.is_(None)))).all()}
    owners = {deal.assigned_to_id for deal in live.values() if deal.assigned_to_id}
    names = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(owners)))).tuples().all()) if owners else {}

    def owner(deal: DealRecord) -> PersonRef | None:
        return PersonRef(id=deal.assigned_to_id, name=names.get(deal.assigned_to_id, "Former teammate")) if deal.assigned_to_id else None

    def item(deal: DealRecord, text: str, since: datetime | None) -> ReviewItem:
        return ReviewItem(deal_id=deal.id, deal_name=deal.name, owner=owner(deal), text=text, since=since, days=store.business_days_between(since, now) if since else 0)

    readings = await momentum.live(session, now, list(live.values()))
    states = {row.deal_id: row for row in (await session.scalars(select(DealStateRecord).where(DealStateRecord.deal_id.in_([deal_id for deal_id, reading in readings.items() if reading.momentum != ON_TRACK])))).all()}
    deals = [
        ReviewDeal(deal_id=deal_id, deal_name=live[deal_id].name, stage_label=pipeline.label(live[deal_id].stage), owner=owner(live[deal_id]), momentum=reading.momentum, reason=reading.reason, flags=reading.flags, note=states[deal_id].deal_note if deal_id in states else None, last_activity_at=live[deal_id].last_activity_at, update_asked_at=states[deal_id].update_asked_at if deal_id in states else None)
        for deal_id, reading in readings.items() if reading.momentum != ON_TRACK
    ]  # fmt: skip
    deals.sort(key=lambda row: (row.momentum != STALLED, row.deal_name))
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
        for row in (await session.scalars(select(DealDraftRecord).where(DealDraftRecord.status.in_(OPEN_DRAFTS), DealDraftRecord.updated_at < old))).all() if row.deal_id in live
    ]  # fmt: skip
    drafts += [
        item(live[row.deal_id], row.title, row.updated_at)
        for row in (await session.scalars(select(DealDocumentRecord).where(DealDocumentRecord.status == DOC_READY, DealDocumentRecord.updated_at < old))).all() if row.deal_id in live
    ]  # fmt: skip
    return DayReview(deals=deals, escalations=escalations, commitments=commitments, decisions=decisions, drafts=drafts)


def digest(review: DayReview) -> tuple[int, str]:
    """The morning email. Nothing to say, no email."""
    lines: list[str] = []
    stalled = [row for row in review.deals if row.momentum == STALLED]
    slowing = [row for row in review.deals if row.momentum == SLOWING]
    for title, rows in (("Stalled", stalled), ("Slowing", slowing)):
        if rows:
            lines.append(f"{title}:")
            lines += [f"- {row.deal_name} ({row.owner.name if row.owner else 'no AE'}): {'; '.join(row.flags) or row.reason or 'see the deal note'}" for row in rows]
    for title, rows in (("Escalations open", review.escalations), ("Overdue commitments", review.commitments), ("Qualified decisions pending", review.decisions), ("Drafts waiting over 24 hours", review.drafts)):
        if rows:
            lines.append(f"{title}:")
            lines += [f"- {row.deal_name}: {row.text}" for row in rows]
    count = len(review.deals) + len(review.escalations) + len(review.commitments) + len(review.decisions) + len(review.drafts)
    return count, "\n".join(lines)


async def ask_for_update(session: AsyncSession, actor: Actor, deal_id: uuid.UUID, now: datetime) -> None:
    if not await can_view(session, actor):
        raise Forbidden("Only Rakesh, John and admins can ask from here.")
    deal = await session.get(DealRecord, deal_id)
    if deal is None or deal.deleted_at is not None:
        raise NotFound("That deal isn't there any more.")
    await tell.nudge(session, deal.assigned_to_id, BELL_UPDATE, f"{actor.name} asked for an update on {deal.name}", f"Add a note or a next step on the deal: {crm_url(f'/deals/{deal.id}')}", deal, now, dedupe=f"update-asked:{deal.id}:{now:%Y%m%d%H%M}")
    (await store.state_of(session, deal.id)).update_asked_at = now
    await session.commit()
