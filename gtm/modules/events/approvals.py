"""Event approvals: a request an ordered chain of approvers answers, generalising the stage request in meddpicc/requests.py.

Three big gates (qualification, commercial, finance) and small ``expense`` requests (booth/AV, shipping, gifts, travel) that carry an
amount, a description and a note. Who answers, and in what order, is event settings data (``approval_chain``); with no chain set,
any admin answers in one step. Nothing is sent: this only records decisions.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events import config
from gtm.modules.events import vocabulary as v
from gtm.modules.events.models import EventApprovalDecisionRecord, EventApprovalRecord, EventRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound, Unprocessable
from gtm.platform.identity import ADMIN_ROLES, UserRecord

WAITING, MORE_INFO, APPROVED, REJECTED, WITHDRAWN = "waiting", "more_info", "approved", "rejected", "withdrawn"


async def request(
    session: AsyncSession, event: EventRecord, actor: Actor, *, kind: str, amount_cents: int | None, currency: str | None, description: str | None, note: str | None, now: datetime,
) -> EventApprovalRecord:
    """The caller commits."""
    if kind not in v.APPROVAL_KINDS:
        raise Unprocessable("Ask for a qualification, commercial, finance or expense approval.")
    if kind == "expense" and not (description or "").strip():
        raise Unprocessable("Say what the money is for.")
    if amount_cents is not None and amount_cents < 0:
        raise Unprocessable("An amount can't be negative.")
    if kind in v.GATE_KINDS:
        open_one = await session.scalar(select(EventApprovalRecord.id).where(EventApprovalRecord.event_id == event.id, EventApprovalRecord.kind == kind, EventApprovalRecord.status.in_((WAITING, MORE_INFO))).limit(1))
        if open_one:
            raise Unprocessable(f"This event already has a {kind} approval waiting.")
    row = EventApprovalRecord(
        id=uuid.uuid4(), event_id=event.id, kind=kind, status=WAITING, step=0, chain=config.chain_of(await config.get(session), kind), amount_cents=amount_cents,
        currency=(currency or event.currency or "USD").upper()[:3], description=(description or "").strip() or None, note=(note or "").strip() or None,
        requested_by_id=actor.user_id, created_at=now, workspace=event.workspace,
    )  # fmt: skip
    session.add(row)
    await session.flush()
    return row


def _matches(step: dict[str, str], user_id: uuid.UUID, role: str | None) -> bool:
    return (bool(step.get("user_id")) and str(step["user_id"]) == str(user_id)) or (bool(step.get("role")) and step["role"] == role)


def may_decide(row: EventApprovalRecord, actor: Actor) -> bool:
    if row.status != WAITING:
        return False
    chain = row.chain or []
    if not chain:
        return actor.role in ADMIN_ROLES
    return row.step < len(chain) and _matches(chain[row.step], actor.user_id, actor.role)


async def current_approvers(session: AsyncSession, row: EventApprovalRecord) -> list[uuid.UUID]:
    """Who is being waited on now."""
    if row.status != WAITING:
        return []
    chain = row.chain or []
    step: dict[str, Any] = chain[row.step] if row.step < len(chain) else {}
    if step.get("user_id"):
        return [uuid.UUID(str(step["user_id"]))]
    roles = [step["role"]] if step.get("role") else sorted(ADMIN_ROLES) if not chain else []
    return list(await session.scalars(select(UserRecord.id).where(UserRecord.role.in_(roles), UserRecord.is_active.is_(True)))) if roles else []


async def _locked(session: AsyncSession, approval_id: uuid.UUID) -> EventApprovalRecord:
    row = await session.get(EventApprovalRecord, approval_id, with_for_update=True)
    if row is None:
        raise NotFound("That approval doesn't exist.")
    return row


async def decide(session: AsyncSession, approval_id: uuid.UUID, actor: Actor, *, decision: str, reason: str | None, now: datetime) -> EventApprovalRecord:
    """Record one approver's word. A yes moves it to the next approver, or finishes it after the last. The caller commits."""
    if decision not in v.DECISIONS:
        raise Unprocessable("That isn't a decision.")
    row = await _locked(session, approval_id)
    if row.status != WAITING:
        raise Unprocessable("This approval isn't waiting for anyone.")
    if not may_decide(row, actor):
        raise Forbidden("It's not your turn to answer this approval.")
    reason = (reason or "").strip() or None
    if decision in v.NEEDS_REASON and not reason:
        raise Unprocessable("Say why.")
    session.add(EventApprovalDecisionRecord(id=uuid.uuid4(), approval_id=row.id, step=row.step, decided_by_id=actor.user_id, decision=decision, reason=reason, decided_at=now, workspace=row.workspace))
    if decision == "more_info":
        row.status = MORE_INFO
    elif decision in v.NEGATIVE:
        row.status, row.outcome, row.decided_at = REJECTED, decision, now
    else:
        row.step += 1
        if row.step >= max(1, len(row.chain or [])):
            row.status, row.outcome, row.decided_at = APPROVED, decision, now
    await session.flush()
    return row


async def answer_more_info(session: AsyncSession, approval_id: uuid.UUID, actor: Actor, *, note: str, now: datetime) -> EventApprovalRecord:
    """The requester's answer puts it back with the same approver."""
    row = await _locked(session, approval_id)
    if row.status != MORE_INFO:
        raise Unprocessable("Nobody has asked for more information.")
    if actor.user_id != row.requested_by_id and actor.role not in ADMIN_ROLES:
        raise Forbidden("Only whoever asked can answer.")
    if not note.strip():
        raise Unprocessable("Write the answer.")
    row.note = f"{row.note}\n\n{note.strip()}" if row.note else note.strip()
    row.status = WAITING
    return row


async def withdraw(session: AsyncSession, approval_id: uuid.UUID, actor: Actor) -> EventApprovalRecord:
    row = await _locked(session, approval_id)
    if row.status not in (WAITING, MORE_INFO):
        raise Unprocessable("It's already answered.")
    if actor.user_id != row.requested_by_id and actor.role not in ADMIN_ROLES:
        raise Forbidden("Only whoever asked can withdraw it.")
    row.status = WITHDRAWN
    return row


async def has_finance_approval(session: AsyncSession, event_id: uuid.UUID) -> bool:
    return bool(await session.scalar(select(EventApprovalRecord.id).where(EventApprovalRecord.event_id == event_id, EventApprovalRecord.kind == "finance", EventApprovalRecord.status == APPROVED).limit(1)))
