"""The Approvals page's endpoints (Finance, Marketing and admins): every event's approval requests in one place, and the two actions on one.

Finance accounts may call ONLY these (and "who am I"): see gtm.platform.finance_access. They return an approval with a short event summary, never
the full event page, so answering from here shows Finance nothing of the checklist, logistics, leads, passes or accounts. Sends nothing.
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Query

from gtm.modules.events import approval_email, approvals, finance
from gtm.modules.events.finance_schemas import FinanceApproval, FinanceApprovals, FinanceComment, FinanceFilter
from gtm.modules.events.schemas import ApprovalDecide
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.types import utc_now_naive

router = APIRouter()


@router.get("/approvals", response_model=FinanceApprovals)
async def list_all_event_approvals(
    session: DbSession, actor: CurrentActor, show: FinanceFilter = Query("all", description="waiting: only what is still open; all: everything, newest first."), limit: int = Query(200, ge=1, le=500),
) -> FinanceApprovals:
    """Every event's approval requests, newest first, with the event's name, dates and organiser, the amount, each answer, who is still needed and the event's files."""
    finance.require_reader(actor)
    return await finance.listing(session, actor, only_waiting=show == "waiting", limit=limit)


@router.post("/finance/approvals/{approval_id}/decide", response_model=FinanceApproval)
async def decide_from_the_approvals_page(approval_id: uuid.UUID, body: ApprovalDecide, session: DbSession, actor: CurrentActor) -> FinanceApproval:
    """The same answer as the event page's, by the same rule (named in the request's approval order, or admin-level when none was set), without the event page back."""
    finance.require_reader(actor)
    await approvals.decide(session, approval_id, actor, decision=body.decision, reason=body.reason, now=utc_now_naive())
    await session.commit()
    return await finance.one(session, approval_id, actor)


@router.post("/finance/approvals/{approval_id}/comment", response_model=FinanceApproval)
async def comment_from_the_approvals_page(approval_id: uuid.UUID, body: FinanceComment, session: DbSession, actor: CurrentActor) -> FinanceApproval:
    """A note on a request by anyone who can read the page. It is not a yes or a no."""
    finance.require_reader(actor)
    now = utc_now_naive()
    row = await finance.comment(session, approval_id, actor, text=body.text, now=now)
    await approval_email.notify(session, row, "comment", actor, body.text, now)
    await session.commit()
    return await finance.one(session, approval_id, actor)
