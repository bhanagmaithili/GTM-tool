"""Asking the Head of Sales to let a move through that's short of what its stage asks.

The AE says why; the Head of Sales approves (the deal moves, and its history says who let it) or declines with what to do
first. The Head of Sales and admins don't ask themselves: they move it anyway with a reason, kept the same way. Either way
the gap stays, so the deal stays pending and its AE is still reminded until the MEDDPICC catches up.
"""
from __future__ import annotations

import uuid
from collections.abc import Iterable
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.dealcycle import tell
from gtm.modules.deals.models import DealRecord
from gtm.modules.meddpicc import readiness
from gtm.modules.meddpicc.models import APPROVED, DECLINED, MOVED_ANYWAY, WAITING, WITHDRAWN, StageRequestRecord
from gtm.modules.meddpicc.schemas import StageRequestView
from gtm.platform.errors import Forbidden, NotFound, Unprocessable
from gtm.platform.identity import ADMIN_ROLES, UserRecord
from gtm.platform.schemas import PersonRef

ASKED, ANSWERED = "meddpicc_request", "meddpicc_request_answered"
TOLD_ROLES = ("sales_head",)  # who hears about a request; with nobody in the role, the CEO does
SHORTEST_REASON = 10


def may_approve(role: str | None) -> bool:
    return role in ADMIN_ROLES


def _path(deal_id: uuid.UUID) -> str:
    return f"/deals/{deal_id}?tab=meddpicc"


async def waiting(session: AsyncSession, deal_ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, StageRequestRecord]:
    ids = list(deal_ids)
    if not ids:
        return {}
    rows = await session.scalars(select(StageRequestRecord).where(StageRequestRecord.deal_id.in_(ids), StageRequestRecord.status == WAITING))
    return {row.deal_id: row for row in rows}


async def view(session: AsyncSession, row: StageRequestRecord, gates: readiness.Gates) -> StageRequestView:
    ids = [i for i in (row.requested_by_id, row.decided_by_id) if i]
    names = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(ids)))).tuples().all()) if ids else {}

    def person(user_id: uuid.UUID | None) -> PersonRef | None:
        return PersonRef(id=user_id, name=names.get(user_id) or "Someone") if user_id else None

    return StageRequestView(
        id=row.id, deal_id=row.deal_id, from_stage=row.from_stage, to_stage=row.to_stage, to_label=gates.label(row.to_stage), missing=[str(item) for item in row.missing or []],
        reason=row.reason, requested_by=person(row.requested_by_id), status=row.status, decided_by=person(row.decided_by_id), decision_note=row.decision_note,  # type: ignore[arg-type]
        created_at=row.created_at, decided_at=row.decided_at,
    )  # fmt: skip


async def _approvers(session: AsyncSession) -> list[uuid.UUID]:
    for roles in (TOLD_ROLES, ("ceo",)):
        found = list(await session.scalars(select(UserRecord.id).where(UserRecord.role.in_(roles), UserRecord.is_active.is_(True))))
        if found:
            return found
    return []


async def _name(session: AsyncSession, user_id: uuid.UUID | None) -> str:
    if user_id is None:
        return "Someone"
    return await session.scalar(select(UserRecord.name).where(UserRecord.id == user_id)) or "Someone"


async def ask(session: AsyncSession, *, user_id: uuid.UUID, role: str, deal: DealRecord, to_stage: str, reason: str, now: datetime) -> StageRequestRecord:
    """The caller commits."""
    if may_approve(role):
        raise Unprocessable("You approve moves yourself: use Move anyway, with your reason.")
    if user_id not in (deal.assigned_to_id, deal.sdr_id):
        raise Forbidden("Only the deal's AE or SDR can ask to move it.")
    gates = await readiness.load(session)
    short = readiness.shortfalls(deal.qualification, gates, deal.stage, to_stage)
    if not short:
        raise Unprocessable(f"Nothing's missing for {gates.label(to_stage)}: move the deal.")
    if (await waiting(session, [deal.id])).get(deal.id):
        raise Unprocessable("This deal already has a request waiting on the Head of Sales.")
    if len(reason.strip()) < SHORTEST_REASON:
        raise Unprocessable("Say why it should move although it's short.")
    row = StageRequestRecord(
        id=uuid.uuid4(), deal_id=deal.id, from_stage=deal.stage, to_stage=to_stage, missing=[item.problem() for item in short], reason=reason.strip(),
        requested_by_id=user_id, status=WAITING, created_at=now,
    )  # fmt: skip
    session.add(row)
    await session.flush()
    who = await _name(session, user_id)
    body = f"Short of: {'; '.join(row.missing)}.\n\nWhy {who} wants to move it: {row.reason}"
    for approver in await _approvers(session):
        await tell.nudge(session, approver, ASKED, f"{who} asks to move {deal.name} to {gates.label(to_stage)}", body, deal, now, dedupe=f"meddpicc-request:{row.id}", path=_path(deal.id))
    return row


async def _answer(session: AsyncSession, row: StageRequestRecord, status: str, user_id: uuid.UUID, note: str | None, now: datetime) -> None:
    row.status, row.decided_by_id, row.decision_note, row.decided_at = status, user_id, (note or "").strip() or None, now
    await tell.clear_bells(session, f"meddpicc-request:{row.id}", now)
    if status == WITHDRAWN or row.requested_by_id == user_id:
        return
    deal = await session.get(DealRecord, row.deal_id)
    gates = await readiness.load(session)
    who, to = await _name(session, user_id), gates.label(row.to_stage)
    if status == APPROVED:
        title = f"{who} approved moving {deal.name} to {to}"
        body = f"It's moved. Still to catch up: {'; '.join(row.missing)}." + (f"\n\n{row.decision_note}" if row.decision_note else "")
    else:
        title, body = f"{who} declined moving {deal.name} to {to}", f"{row.decision_note}\n\nIt stays where it is until it has what {to} asks."
    await tell.nudge(session, row.requested_by_id, ANSWERED, title, body, deal, now, dedupe=f"meddpicc-answer:{row.id}", path=_path(deal.id))


async def approve_for_move(session: AsyncSession, *, user_id: uuid.UUID, role: str, deal_id: uuid.UUID, to_stage: str, request_id: uuid.UUID, note: str | None, now: datetime) -> None:
    """Called by the move itself, so the approval and the move commit together. The caller commits."""
    if not may_approve(role):
        raise Forbidden("Only the Head of Sales and admins approve moves.")
    row = await session.get(StageRequestRecord, request_id, with_for_update=True)
    if row is None or row.deal_id != deal_id:
        raise NotFound("No such request on this deal.")
    if row.status != WAITING:
        raise Unprocessable("This request isn't waiting any more.")
    if row.to_stage != to_stage:
        gates = await readiness.load(session)
        raise Unprocessable(f"The request was to move it to {gates.label(row.to_stage)}.")
    await _answer(session, row, APPROVED, user_id, note, now)


async def move_anyway(session: AsyncSession, *, user_id: uuid.UUID, role: str, deal_id: uuid.UUID, from_stage: str, to_stage: str, short: list[readiness.Check], reason: str | None, now: datetime) -> None:
    """The Head of Sales or an admin moving a deal that's short, with their reason kept like a request. The caller commits."""
    if not may_approve(role):
        raise Forbidden("Only the Head of Sales and admins can move a deal that's short. Ask the Head of Sales instead.")
    if len((reason or "").strip()) < SHORTEST_REASON:
        raise Unprocessable("Say why it should move although it's short.")
    for row in (await waiting(session, [deal_id])).values():
        await _answer(session, row, APPROVED, user_id, reason, now)
    session.add(StageRequestRecord(
        id=uuid.uuid4(), deal_id=deal_id, from_stage=from_stage, to_stage=to_stage, missing=[item.problem() for item in short], reason=(reason or "").strip(),
        requested_by_id=user_id, status=MOVED_ANYWAY, decided_by_id=user_id, decided_at=now, created_at=now,
    ))  # fmt: skip


async def _waiting_row(session: AsyncSession, request_id: uuid.UUID) -> StageRequestRecord:
    row = await session.get(StageRequestRecord, request_id, with_for_update=True)
    if row is None:
        raise NotFound("No such request.")
    if row.status != WAITING:
        raise Unprocessable("This request isn't waiting any more.")
    return row


async def decline(session: AsyncSession, *, user_id: uuid.UUID, role: str, request_id: uuid.UUID, note: str, now: datetime) -> StageRequestRecord:
    if not may_approve(role):
        raise Forbidden("Only the Head of Sales and admins decline moves.")
    row = await _waiting_row(session, request_id)
    await _answer(session, row, DECLINED, user_id, note, now)
    return row


async def withdraw(session: AsyncSession, *, user_id: uuid.UUID, role: str, request_id: uuid.UUID, now: datetime) -> StageRequestRecord:
    row = await _waiting_row(session, request_id)
    if row.requested_by_id != user_id and not may_approve(role):
        raise Forbidden("Only whoever asked can withdraw it.")
    await _answer(session, row, WITHDRAWN, user_id, None, now)
    return row
