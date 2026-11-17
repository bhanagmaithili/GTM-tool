"""My day tasks for a reference request (D41-2, D41-3). Only task rows: nothing is sent to a customer from here.

The reference customer's account owner gets 'Answer the reference request' when the request is picked; once they approve, the person who asked gets 'Hold the reference call' (it closes
by itself when the call shows in a synced meeting and is marked given). Every one is closed when the request is answered, cancelled or the call is given.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import select, update

from gtm.modules.advocacy.reference_models import ReferenceRequestRecord as Request
from gtm.modules.events.checklist import due_at_for
from gtm.modules.tasks.repo import tasks
from gtm.platform import workspace

SOURCE = "reference_request"
ANSWER_DAYS, CALL_DAYS = 2, 14  # an answer is due in two days, a call within two weeks of the approval


def _key(request_id: uuid.UUID, kind: str) -> str:
    return f"{SOURCE}:{request_id}:{kind}"


async def _open(session, request: Request, kind: str, who: uuid.UUID | None, side: str, title: str, description: str, days: int, now: datetime, account_id: uuid.UUID | None) -> bool:
    if who is None or await session.scalar(select(tasks.c.id).where(tasks.c.system_key == _key(request.id, kind), tasks.c.status == "open").limit(1)):
        return False
    await session.execute(tasks.insert().values(
        id=uuid.uuid4(), entity_type="company" if account_id else "user", entity_id=account_id or who, task_type="system", title=title[:500], description=description[:2000], status="open", priority="medium",
        source=SOURCE, system_key=_key(request.id, kind), due_at=await due_at_for(session, who, (now + timedelta(days=days)).date()), assigned_to_id=who, workspace=side, created_at=now, updated_at=now))  # fmt: skip
    return True


async def ask_owner(session, request: Request, customer: str, asked_by: str, now: datetime, account_id: uuid.UUID | None) -> bool:
    """The account owner has a request to answer: yes or no, in the Reference requests list."""
    return await _open(session, request, "answer", request.owner_id, workspace.SALES, f"Answer the reference request for {customer}",
                       f"{asked_by} would like to use {customer} as a reference ({request.need[:300]}). Say yes or no in Reference requests. Nothing is sent to {customer} until you approve.", ANSWER_DAYS, now, account_id)  # fmt: skip


async def hold_call(session, request: Request, customer: str, now: datetime, account_id: uuid.UUID | None) -> bool:
    """Approved: the person who asked sets up the call. It closes when the call shows in a synced meeting."""
    return await _open(session, request, "call", request.requested_by_id, workspace.MARKETING, f"Hold the reference call with {customer}",
                       f"{customer} was approved as a reference ({request.need[:300]}). Book the call. It is marked given by itself when it shows in the calendar or tl;dv.", CALL_DAYS, now, account_id)  # fmt: skip


async def close(session, request: Request, now: datetime, kinds: tuple[str, ...] = ("answer", "call")) -> None:
    await session.execute(update(tasks).where(tasks.c.system_key.in_([_key(request.id, k) for k in kinds]), tasks.c.status == "open").values(status="completed", completed_at=now, updated_at=now))
