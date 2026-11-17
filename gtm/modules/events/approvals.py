"""Event approvals: a request a chain of approvers answers, one after another or all of them in any order, generalising the stage request in meddpicc/requests.py.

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

from gtm.modules.events import approval_activity, config
from gtm.modules.events import vocabulary as v
from gtm.modules.events.models import EventApprovalActivityRecord, EventApprovalDecisionRecord, EventApprovalRecord, EventRecord
from gtm.modules.sourcing.models import StudioJobSlotRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound, Unprocessable
from gtm.platform.identity import ADMIN_ROLES, UserRecord

WAITING, MORE_INFO, APPROVED, REJECTED, WITHDRAWN = "waiting", "more_info", "approved", "rejected", "withdrawn"


async def request(
    session: AsyncSession, event: EventRecord, actor: Actor, *, kind: str, amount_cents: int | None, currency: str | None, description: str | None, note: str | None, now: datetime, vendor: str | None = None,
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
    settings = await config.get(session)
    row = EventApprovalRecord(
        id=uuid.uuid4(), event_id=event.id, kind=kind, status=WAITING, step=0, chain=config.chain_of(settings, kind), mode=config.mode_of(settings, kind), amount_cents=amount_cents,
        currency=(currency or event.currency or "USD").upper()[:3], description=(description or "").strip() or None, note=(note or "").strip() or None,
        requested_by_id=actor.user_id, created_at=now, workspace=event.workspace, vendor=(vendor or "").strip() or None,
    )  # fmt: skip
    session.add(row)
    await session.flush()
    await approval_activity.record(session, row, "ask", row.description, actor.user_id, now)
    return row


def _matches(step: dict[str, str], user_id: uuid.UUID, role: str | None) -> bool:
    return (bool(step.get("user_id")) and str(step["user_id"]) == str(user_id)) or (bool(step.get("role")) and step["role"] == role)


def _is_all(row: EventApprovalRecord) -> bool:
    return (row.mode or "sequence") == "all" and bool(row.chain)


def _yes(decisions: list[EventApprovalDecisionRecord]) -> list[EventApprovalDecisionRecord]:
    """The positive answers only: a comment, a "more information" or a no never satisfies a step."""
    return [d for d in decisions if d.decision in v.POSITIVE]


def _unsatisfied(row: EventApprovalRecord, decisions: list[EventApprovalDecisionRecord]) -> list[int]:
    done = {d.step for d in _yes(decisions)}
    return [i for i in range(len(row.chain or [])) if i not in done]


def _step_for(row: EventApprovalRecord, actor: Actor, decisions: list[EventApprovalDecisionRecord]) -> int | None:
    """In "all" mode, the one step this person answers: the first unsatisfied step they match, a named person's step before a role's step.
    Nobody answers twice: someone who has already said yes has used their step."""
    if any(d.decided_by_id == actor.user_id for d in _yes(decisions)):
        return None
    chain = row.chain or []
    open_steps = _unsatisfied(row, decisions)
    for wants_user in (True, False):
        for i in open_steps:
            if bool(chain[i].get("user_id")) == wants_user and _matches(chain[i], actor.user_id, actor.role):
                return i
    return None


FIT_SLOT = "events.fit_research"


async def fit_check_on(session: AsyncSession) -> bool:
    """True while the event fit check is switched on (the events.fit_research slot is enabled with an agent). Only then does the Qualified gate apply and the
    qualification decision (Go, Go small, Skip) belong to the CEO alone; while it is off every approval, qualification included, works as it always did."""
    slot = await session.get(StudioJobSlotRecord, FIT_SLOT)
    return slot is not None and bool(slot.ready)


def may_decide(row: EventApprovalRecord, actor: Actor, decisions: list[EventApprovalDecisionRecord] | None = None, *, ceo_only: bool = False) -> bool:
    """``decisions`` is this request's decision rows; only "all" mode needs them (without them nobody has answered yet). ``ceo_only``: the fit check is on, so a
    qualification (the fit-summary decision) is the CEO's alone and the other approvers can only comment."""
    if row.status != WAITING:
        return False
    if ceo_only and row.kind == "qualification":
        return actor.role == "ceo"
    chain = row.chain or []
    if not chain:
        return actor.role in ADMIN_ROLES
    if _is_all(row):
        return _step_for(row, actor, decisions or []) is not None
    return row.step < len(chain) and _matches(chain[row.step], actor.user_id, actor.role)


async def live_decisions(session: AsyncSession, approval_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[EventApprovalDecisionRecord]]:
    """Each request's answers that still count, oldest first. A "reset" activity line (see ``reset``) names the yes answers it set aside; those rows stay in
    the table as history but are left out here, so every count (who is still needed, who may answer, the step) ignores them."""
    if not approval_ids:
        return {}
    ignored: set[str] = set()
    for ref in (await session.scalars(select(EventApprovalActivityRecord.ref).where(EventApprovalActivityRecord.approval_id.in_(approval_ids), EventApprovalActivityRecord.kind == "reset"))).all():
        ignored |= {str(i) for i in (ref or {}).get("ignored", [])}
    out: dict[uuid.UUID, list[EventApprovalDecisionRecord]] = {i: [] for i in approval_ids}
    for d in (await session.scalars(select(EventApprovalDecisionRecord).where(EventApprovalDecisionRecord.approval_id.in_(approval_ids)).order_by(EventApprovalDecisionRecord.decided_at))).all():
        if str(d.id) not in ignored:
            out[d.approval_id].append(d)
    return out


async def _decisions_of(session: AsyncSession, approval_id: uuid.UUID) -> list[EventApprovalDecisionRecord]:
    return (await live_decisions(session, [approval_id]))[approval_id]


async def reset_yes_answers(session: AsyncSession, row: EventApprovalRecord, actor_id: uuid.UUID | None, text: str, now: datetime) -> bool:
    """Money-safety: the amount or currency changed after someone already said yes, so those yes answers no longer count. Nothing is deleted or edited:
    one "reset" line in the request's history names the answers it sets aside, the status goes back to waiting and the step back to 0 (nobody satisfied).
    Does nothing, and returns False, when there is no live yes. The caller commits."""
    if row.status not in (WAITING, MORE_INFO):
        return False
    yes = _yes(await _decisions_of(session, row.id))
    if not yes:
        return False
    await approval_activity.record(session, row, "reset", text, actor_id, now, {"ignored": [str(d.id) for d in yes]})
    row.status, row.step = WAITING, 0
    return True


async def current_approvers(session: AsyncSession, row: EventApprovalRecord, decisions: list[EventApprovalDecisionRecord] | None = None) -> list[uuid.UUID]:
    """Who is being waited on now. In "all" mode, the people of every step still unanswered."""
    if row.status != WAITING:
        return []
    chain = row.chain or []
    if _is_all(row):
        decisions = await _decisions_of(session, row.id) if decisions is None else decisions
        answered = {d.decided_by_id for d in _yes(decisions)}
        people: list[uuid.UUID] = []
        for i in _unsatisfied(row, decisions):
            step = chain[i]
            found = [uuid.UUID(str(step["user_id"]))] if step.get("user_id") else list(await session.scalars(select(UserRecord.id).where(UserRecord.role == step.get("role"), UserRecord.is_active.is_(True))))
            people += [u for u in found if u not in answered and u not in people]
        return people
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
    """Record one approver's word. In a sequence a yes moves it to the next approver, or finishes it after the last. In "all" mode each
    step is answered once, in any order, and it finishes when every step has a yes; a no ends it at once either way. The caller commits."""
    if decision not in v.DECISIONS:
        raise Unprocessable("That isn't a decision.")
    row = await _locked(session, approval_id)
    if row.status != WAITING:
        raise Unprocessable("This approval isn't waiting for anyone.")
    decisions = await _decisions_of(session, row.id) if _is_all(row) else []
    ceo_only = row.kind == "qualification" and await fit_check_on(session)
    if not may_decide(row, actor, decisions, ceo_only=ceo_only):
        raise Forbidden("Only the CEO records the Go, Go small or Skip decision; you can comment on it." if ceo_only else "You've already answered this approval." if _is_all(row) and any(d.decided_by_id == actor.user_id for d in _yes(decisions)) else "It's not your turn to answer this approval.")
    reason = (reason or "").strip() or None
    if (decision in v.NEEDS_REASON or (row.kind == "qualification" and decision in v.POSITIVE)) and not reason:
        raise Unprocessable("Say why.")  # a shortlist Go, Go small or Skip is kept with who, when and why
    step = _step_for(row, actor, decisions) if _is_all(row) else row.step
    session.add(EventApprovalDecisionRecord(id=uuid.uuid4(), approval_id=row.id, step=row.step if step is None else step, decided_by_id=actor.user_id, decision=decision, reason=reason, decided_at=now, workspace=row.workspace))
    if decision == "more_info":
        row.status = MORE_INFO
    elif decision in v.NEGATIVE:
        row.status, row.outcome, row.decided_at = REJECTED, decision, now
    elif ceo_only:  # the CEO's yes is final: Go, or Go small (with its reason)
        row.status, row.outcome, row.decided_at = APPROVED, decision, now
    elif _is_all(row):
        row.step += 1
        if row.step >= len(row.chain):
            row.status, row.outcome, row.decided_at = APPROVED, decision, now
    else:
        row.step += 1
        if row.step >= max(1, len(row.chain or [])):
            row.status, row.outcome, row.decided_at = APPROVED, decision, now
    await session.flush()
    return row


async def comment(session: AsyncSession, approval_id: uuid.UUID, actor: Actor, *, text: str, now: datetime) -> EventApprovalRecord:
    """A note on the request, kept with who and when. It is not an answer: the status and the step never change. The caller commits."""
    row = await _locked(session, approval_id)
    text = (text or "").strip()
    if not text:
        raise Unprocessable("Write the comment.")
    session.add(EventApprovalDecisionRecord(id=uuid.uuid4(), approval_id=row.id, step=row.step, decided_by_id=actor.user_id, decision=v.COMMENT, reason=text, decided_at=now, workspace=row.workspace))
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


GO_WORDS = frozenset({"go", "go_with_changes", "approve"})


async def recorded_go(session: AsyncSession, event_id: uuid.UUID) -> EventApprovalRecord | None:
    """The shortlist decision: the event's latest qualification approval, when it ended as a yes (Go, Go small). A Skip (no go), or a request still open, is not a Go."""
    latest = await session.scalar(select(EventApprovalRecord).where(EventApprovalRecord.event_id == event_id, EventApprovalRecord.kind == "qualification", EventApprovalRecord.status.in_((APPROVED, REJECTED))).order_by(EventApprovalRecord.decided_at.desc().nullslast(), EventApprovalRecord.created_at.desc()).limit(1))
    return latest if latest is not None and latest.status == APPROVED and latest.outcome in GO_WORDS else None
