"""Moving a deal because of what the deal cycle saw, and the decisions a stage asks for (spec 33.3, 33.10)."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.dealcycle import ladder, store
from gtm.modules.dealcycle.models import DealStateRecord
from gtm.modules.dealcycle.vocabulary import HELD_OF_EITHER, HELD_STAGE, HELD_STAGES, IMPORTED_SOURCE, ITEM_QUALIFIED, LOST, LOST_STAGE, NOT_QUALIFIED_STAGES, PARTNER_FIRST_STAGE, QUALIFIED_STAGE, QUALIFY_BUSINESS_DAYS
from gtm.modules.deals import owners, stage_notes
from gtm.modules.deals.models import DealRecord, StageHistoryRecord
from gtm.modules.meddpicc import readiness
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable

SOURCE = "deal_cycle"
MIN_REASON = 10


def _move(session: AsyncSession, deal: DealRecord, to: str, *, by: uuid.UUID | None, note: str, reason: str, moved_by: str, now: datetime) -> None:
    before = deal.stage
    deal.stage, deal.stage_entered_at, deal.days_in_stage, deal.updated_at = to, now, 0, now
    session.add(StageHistoryRecord(id=uuid.uuid4(), deal_id=deal.id, from_stage=before, to_stage=to, changed_by_id=by, changed_at=now, reason=reason[:500], source=SOURCE))
    stage_notes.add(session, deal.id, before, to, by, stage_notes.StageNoteIn(note=note, reason_category=reason if reason in stage_notes.reasons() else "other", keep_watching="yes"), now, moved_by=moved_by)


async def start_qualifying(session: AsyncSession, deal: DealRecord, now: datetime) -> None:
    state = await store.state_of(session, deal.id)
    if state.qualified_status is None:
        state.qualified_status, state.qualified_due_at = "pending", store.add_business_days(now, QUALIFY_BUSINESS_DAYS)


async def held(session: AsyncSession, deal: DealRecord, summary: str, now: datetime) -> None:
    """The first meeting has notes: the one stage move the agent makes by itself, with the summary as its note."""
    partner = deal.stage == PARTNER_FIRST_STAGE
    _move(session, deal, HELD_OF_EITHER.get(deal.stage, HELD_STAGE), by=None, note=summary or "The first meeting happened, and its notes are on the deal.", reason="other", moved_by="agent", now=now)
    await owners.fill(session, deal, now)
    if not partner:  # the qualified decision moves a deal to a Sales stage; how a partner is qualified is Rakesh's to decide
        await start_qualifying(session, deal, now)


def _may_decide(actor: Actor, deal: DealRecord) -> None:
    if actor.user_id not in (deal.assigned_to_id, deal.sdr_id) and not actor.is_admin:
        raise Forbidden("Only the deal's AE can decide this.")


async def decide_qualified(session: AsyncSession, actor: Actor, deal_id: uuid.UUID, *, qualified: bool, reason: str | None, stage: str | None, now: datetime) -> DealStateRecord:
    deal = await session.get(DealRecord, deal_id)
    if deal is None or deal.deleted_at is not None:
        raise NotFound("That deal isn't there any more.")
    _may_decide(actor, deal)
    state = await store.state_of(session, deal.id)
    if state.qualified_status not in (None, "pending"):
        raise Conflict("That's already been decided.")
    cleaned = (reason or "").strip()
    if qualified:
        gates = await readiness.load(session)
        if short := readiness.shortfalls(deal.qualification, gates, deal.stage, QUALIFIED_STAGE):
            raise Unprocessable(f"{gates.label(QUALIFIED_STAGE)} needs more MEDDPICC first: {'; '.join(item.problem() for item in short)}. Update it on the deal's MEDDPICC tab, or move the deal from its page to ask the Head of Sales.")
        _move(session, deal, QUALIFIED_STAGE, by=actor.user_id, note=cleaned or "Marked qualified after the demo.", reason="other", moved_by="rep", now=now)
        await owners.fill(session, deal, now)
    else:
        if len(cleaned) < MIN_REASON:
            raise Unprocessable("Say why it isn't qualified, in a few words.")
        if stage not in NOT_QUALIFIED_STAGES:
            raise Unprocessable("A deal that isn't qualified goes to nurture or cold.")
        # The intent agent keeps watching, whichever it is.
        _move(session, deal, stage, by=actor.user_id, note=cleaned, reason="other", moved_by="rep", now=now)
        deal.keep_watching = "yes"
    state.qualified_status, state.qualified_reason, state.qualified_at, state.qualified_by_id = "qualified" if qualified else "not_qualified", cleaned or None, now, actor.user_id
    await ladder.resolve(session, ITEM_QUALIFIED, str(deal.id), now)
    return state


async def apply_update(deal: DealRecord, update: dict[str, Any], now: datetime) -> None:
    """What the AE accepted. A stage has been moved through the usual dialog by now, so its gates have run."""
    field, value = update.get("field"), update.get("value")
    if field == "close_date":
        try:
            deal.close_date = date.fromisoformat(str(value)[:10])
        except ValueError:
            raise Unprocessable("That close date doesn't read as a date.") from None
    elif field == "amount":
        try:
            deal.value = Decimal(str(value).replace(",", "").replace("$", "").strip())
        except InvalidOperation:
            raise Unprocessable("That amount doesn't read as a number.") from None
    elif field == "next_step":
        deal.next_step, deal.next_step_updated_at = str(value or "").strip() or None, now
    deal.updated_at = now


async def scan_held_by_hand(session: AsyncSession, started_at: datetime | None, now: datetime) -> int:
    """A rep moved it to Demo done or Discovery done themselves. The five days start the same way. What was there before the deal cycle isn't asked about."""
    if started_at is None:
        return 0
    known = select(DealStateRecord.deal_id).where(DealStateRecord.qualified_status.is_not(None))
    deals = (await session.scalars(select(DealRecord).where(DealRecord.stage.in_(HELD_STAGES), DealRecord.deleted_at.is_(None), DealRecord.stage_entered_at >= started_at, DealRecord.source.is_distinct_from(IMPORTED_SOURCE), DealRecord.id.not_in(known)).limit(50))).all()
    for deal in deals:
        await start_qualifying(session, deal, deal.stage_entered_at or now)
    return len(deals)


async def scan_lost(session: AsyncSession, started_at: datetime | None, now: datetime) -> int:
    """Closed lost: ask the agent for a short loss review, once (spec 33.10)."""
    if started_at is None:
        return 0
    asked = select(DealStateRecord.deal_id).where(DealStateRecord.loss_requested_at.is_not(None))
    deals = (await session.scalars(select(DealRecord).where(DealRecord.stage == LOST_STAGE, DealRecord.deleted_at.is_(None), DealRecord.stage_entered_at >= started_at, DealRecord.source.is_distinct_from(IMPORTED_SOURCE), DealRecord.id.not_in(asked)).limit(20))).all()
    queued = 0
    for deal in deals:
        if await store.queue_run(session, deal, LOST, now) is not None:
            (await store.state_of(session, deal.id)).loss_requested_at = now
            queued += 1
    return queued


def _date_of(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return None


async def confirm_loss_review(session: AsyncSession, actor: Actor, deal_id: uuid.UUID, text: str, now: datetime) -> DealStateRecord:
    """It goes on the stage note, so the intent agent knows what would reopen the deal."""
    deal = await session.get(DealRecord, deal_id)
    if deal is None:
        raise NotFound("That deal isn't there any more.")
    _may_decide(actor, deal)
    cleaned = text.strip()
    if not cleaned:
        raise Unprocessable("Write the review, or edit what's there.")
    state = await store.state_of(session, deal.id)
    state.loss_review, state.loss_review_confirmed_at = cleaned, now
    back = _date_of((state.loss_review_detail or {}).get("reengage_date"))
    if back is not None and deal.revisit_date is None and not deal.do_not_target:
        deal.revisit_date = back
    note = await session.scalar(select(stage_notes.StageNoteRecord).where(stage_notes.StageNoteRecord.deal_id == deal.id, stage_notes.StageNoteRecord.to_stage == LOST_STAGE).order_by(stage_notes.StageNoteRecord.created_at.desc()).limit(1))
    if note is not None:
        note.note = f"{note.note}\n\nLoss review: {cleaned}" if note.note else f"Loss review: {cleaned}"
    return state
