"""Budget and approvals API. The Marketing workspace reads and writes requests; the decisions are a marketing admin's (and the CEO's above the annual plan). Nothing here changes a budget in an ad platform."""
from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field
from sqlalchemy import select

from gtm.modules.marketing_budget import service
from gtm.modules.marketing_budget.models import BudgetCommentRecord as Comment
from gtm.modules.marketing_budget.models import BudgetLineRecord as Line
from gtm.modules.marketing_budget.models import BudgetPlanRecord as Plan
from gtm.modules.marketing_budget.models import BudgetRequestRecord as Request
from gtm.modules.marketing_plan.access import is_marketing_admin
from gtm.modules.marketing_plan.models import ChannelRecord
from gtm.platform.auth import CurrentActor, require_capability
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/marketing-budget", tags=["marketing-budget"], dependencies=[require_capability("marketing_workspace")])
Status = Literal["draft", "to_review", "sent_back", "to_ceo", "asked", "ready_to_do", "rejected", "done"]
TABS = {"to_review": ("to_review", "to_ceo", "asked"), "sent_back": ("sent_back", "draft"), "ready_to_do": ("ready_to_do",), "done": ("done", "rejected")}


class CommentView(BaseModel):
    id: uuid.UUID
    kind: str
    body: str
    open: bool
    author: str | None
    at: datetime


class RequestView(BaseModel):
    id: uuid.UUID
    channel: str
    month: str
    from_amount: Decimal
    to_amount: Decimal
    currency: str
    reason: str
    status: Status
    above_plan: bool
    created_by: str | None
    created_by_id: uuid.UUID | None
    created_at: datetime
    submitted_at: datetime | None
    done_amount: Decimal | None
    done_by: str | None
    done_at: datetime | None
    open_comments: int = 0
    mine: bool = False
    comments: list[CommentView] = Field(default_factory=list)


class RequestList(BaseModel):
    items: list[RequestView]
    counts: dict[str, int]


class NewRequest(BaseModel):
    channel: str = Field(max_length=120)
    month: str
    to_amount: Decimal
    reason: str = Field(max_length=2000)


class EditRequest(BaseModel):
    to_amount: Decimal | None = None
    reason: str | None = Field(None, max_length=2000)


class Words(BaseModel):
    comment: str = Field(max_length=2000)


class Approve(BaseModel):
    anyway: bool = False


class CeoDecision(BaseModel):
    action: Literal["approve", "reject", "ask"]
    comment: str | None = Field(None, max_length=2000)


class Done(BaseModel):
    new_amount: Decimal


class LineIn(BaseModel):
    channel: str = Field(max_length=120)
    month: str
    amount: Decimal


class PlanIn(BaseModel):
    fiscal_year: str = Field(pattern=r"^FY\d{2}-\d{2}$")
    annual_total: Decimal
    start_month: int = Field(4, ge=1, le=12)


class PlanView(BaseModel):
    fiscal_year: str
    start_month: int
    annual_total: Decimal
    currency: str


class Overview(BaseModel):
    plan: PlanView | None
    months: list[str]
    channels: list[str]
    lines: dict[str, dict[str, Decimal]] = Field(description="channel -> month -> budget")
    month_totals: dict[str, Decimal]
    year_total: Decimal
    over_plan: bool
    can_edit: bool
    can_decide: bool
    is_ceo: bool


async def _names(session: DbSession, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    wanted = {i for i in ids if i}
    if not wanted:
        return {}
    return {r.id: r.name for r in (await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(wanted)))).all()}


async def _views(session: DbSession, rows: list[Request], me: uuid.UUID | None, *, with_comments: bool) -> list[RequestView]:
    comments: dict[uuid.UUID, list[Comment]] = {}
    if rows:
        for c in (await session.scalars(select(Comment).where(Comment.request_id.in_([r.id for r in rows])).order_by(Comment.at))).all():
            comments.setdefault(c.request_id, []).append(c)
    names = await _names(session, {r.created_by_id for r in rows} | {r.done_by_id for r in rows} | {c.author_id for cs in comments.values() for c in cs})
    out = []
    for r in rows:
        mine = comments.get(r.id, [])
        out.append(RequestView(
            id=r.id, channel=r.channel, month=r.month, from_amount=r.from_amount, to_amount=r.to_amount, currency=r.currency, reason=r.reason, status=r.status, above_plan=r.above_plan,
            created_by=names.get(r.created_by_id) if r.created_by_id else None, created_by_id=r.created_by_id, created_at=r.created_at, submitted_at=r.submitted_at, done_amount=r.done_amount,
            done_by=names.get(r.done_by_id) if r.done_by_id else None, done_at=r.done_at, open_comments=sum(1 for c in mine if c.kind == "comment" and c.open), mine=r.created_by_id is not None and r.created_by_id == me,
            comments=[CommentView(id=c.id, kind=c.kind, body=c.body, open=c.open, author=names.get(c.author_id) if c.author_id else None, at=c.at) for c in mine] if with_comments else [],
        ))  # fmt: skip
    return out


async def _one(session: DbSession, request_id: uuid.UUID, actor: CurrentActor) -> RequestView:
    return (await _views(session, [await service.get_request(session, request_id)], actor.user_id, with_comments=True))[0]


def _admin(actor: CurrentActor) -> None:
    if not is_marketing_admin(actor):
        raise Forbidden("Deciding a budget request is for the marketing admin.")


@router.get("/overview", response_model=Overview)
async def budget_overview(session: DbSession, actor: CurrentActor, fiscal_year: str | None = Query(None, pattern=r"^FY\d{2}-\d{2}$")) -> Overview:
    """The monthly budget by channel for one fiscal year (the one with a plan, else the latest), and whether the year is over its annual plan."""
    plans = list((await session.scalars(select(Plan).order_by(Plan.fiscal_year.desc()))).all())
    plan = next((p for p in plans if p.fiscal_year == fiscal_year), None) if fiscal_year else (plans[0] if plans else None)
    start = plan.start_month if plan else 4
    label = plan.fiscal_year if plan else (fiscal_year or service.fiscal_year_of(utc_now_naive().strftime("%Y-%m"), start))
    months = service.months_of(label, start)
    rows = list((await session.scalars(select(Line).where(Line.month.in_(months)))).all())
    lines: dict[str, dict[str, Decimal]] = {}
    for r in rows:
        lines.setdefault(r.channel, {})[r.month] = r.amount
    known = {c for c in (await session.scalars(select(ChannelRecord.name))).all()}
    channels = sorted(set(lines) | known)
    totals = {m: sum((v.get(m, Decimal("0")) for v in lines.values()), Decimal("0")) for m in months}
    total = sum(totals.values(), Decimal("0"))
    return Overview(plan=PlanView(fiscal_year=plan.fiscal_year, start_month=plan.start_month, annual_total=plan.annual_total, currency=plan.currency) if plan else None, months=months, channels=channels, lines=lines, month_totals=totals,
                    year_total=total, over_plan=bool(plan and total > plan.annual_total), can_edit=is_marketing_admin(actor), can_decide=is_marketing_admin(actor), is_ceo=actor.role == "ceo")  # fmt: skip


@router.put("/plan", response_model=PlanView)
async def put_plan(body: PlanIn, session: DbSession, actor: CurrentActor) -> PlanView:
    """The annual budget a fiscal year is held against (marketing admins). A request that would take the year over it goes to the CEO."""
    _admin(actor)
    plan = await session.scalar(select(Plan).where(Plan.fiscal_year == body.fiscal_year))
    if plan is None:
        plan = Plan(id=uuid.uuid4(), fiscal_year=body.fiscal_year)
        session.add(plan)
    plan.annual_total, plan.start_month, plan.updated_by_id, plan.updated_at = service.money(body.annual_total), body.start_month, actor.user_id, utc_now_naive()
    await session.commit()
    return PlanView(fiscal_year=plan.fiscal_year, start_month=plan.start_month, annual_total=plan.annual_total, currency=plan.currency)


@router.put("/lines", response_model=Overview)
async def put_line(body: LineIn, session: DbSession, actor: CurrentActor) -> Overview:
    """Set one month of one channel's budget directly (marketing admins: the starting plan). A change to a month already running goes through a request."""
    _admin(actor)
    channel = " ".join(body.channel.split())
    month = service.clean_month(body.month)
    await service.set_line(session, channel, month, service.money(body.amount), actor.user_id, utc_now_naive())
    await session.commit()
    plan = await service.plan_for(session, month)
    return await budget_overview(session, actor, plan.fiscal_year if plan else None)


@router.get("/requests", response_model=RequestList)
async def list_requests(session: DbSession, actor: CurrentActor, tab: Literal["to_review", "sent_back", "ready_to_do", "done"] | None = None) -> RequestList:
    """Requests by tab: To review (waiting for the Reviewer or the CEO), Sent back, Ready to do, Done. Newest first."""
    rows = list((await session.scalars(select(Request).order_by(Request.created_at.desc()).limit(500))).all())
    counts = {t: sum(1 for r in rows if r.status in states) for t, states in TABS.items()}
    shown = [r for r in rows if tab is None or r.status in TABS[tab]]
    return RequestList(items=await _views(session, shown, actor.user_id, with_comments=False), counts=counts)


@router.get("/requests/{request_id}", response_model=RequestView)
async def get_request(request_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> RequestView:
    return await _one(session, request_id, actor)


@router.post("/requests", response_model=RequestView)
async def create_request(body: NewRequest, session: DbSession, actor: CurrentActor) -> RequestView:
    row = await service.create(session, actor, body.channel, body.month, body.to_amount, body.reason, utc_now_naive())
    await session.commit()
    return await _one(session, row.id, actor)


@router.put("/requests/{request_id}", response_model=RequestView)
async def edit_request(request_id: uuid.UUID, body: EditRequest, session: DbSession, actor: CurrentActor) -> RequestView:
    await service.edit(session, actor, await service.get_request(session, request_id, lock=True), body.to_amount, body.reason, is_marketing_admin(actor))
    await session.commit()
    return await _one(session, request_id, actor)


@router.post("/requests/{request_id}/submit", response_model=RequestView)
async def submit_request(request_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> RequestView:
    await service.submit(session, actor, await service.get_request(session, request_id, lock=True), utc_now_naive(), is_marketing_admin(actor))
    await session.commit()
    return await _one(session, request_id, actor)


@router.post("/requests/{request_id}/send-back", response_model=RequestView)
async def send_back_request(request_id: uuid.UUID, body: Words, session: DbSession, actor: CurrentActor) -> RequestView:
    """Send back: a comment is required, and the writer sees it on the Sent back tab."""
    _admin(actor)
    await service.send_back(session, actor, await service.get_request(session, request_id, lock=True), body.comment, utc_now_naive())
    await session.commit()
    return await _one(session, request_id, actor)


@router.post("/requests/{request_id}/approve", response_model=RequestView)
async def approve_request(request_id: uuid.UUID, body: Approve, session: DbSession, actor: CurrentActor) -> RequestView:
    """Approve: Ready to do, or on to the CEO when the year would pass the annual plan. Open comments ask first (send anyway=true to approve with them open)."""
    _admin(actor)
    await service.approve(session, actor, await service.get_request(session, request_id, lock=True), utc_now_naive(), anyway=body.anyway)
    await session.commit()
    return await _one(session, request_id, actor)


@router.post("/requests/{request_id}/ceo", response_model=RequestView)
async def ceo_decision(request_id: uuid.UUID, body: CeoDecision, session: DbSession, actor: CurrentActor) -> RequestView:
    await service.ceo_decide(session, actor, await service.get_request(session, request_id, lock=True), body.action, body.comment, utc_now_naive())
    await session.commit()
    return await _one(session, request_id, actor)


@router.post("/requests/{request_id}/comments", response_model=RequestView)
async def add_comment(request_id: uuid.UUID, body: Words, session: DbSession, actor: CurrentActor) -> RequestView:
    await service.comment(session, actor, await service.get_request(session, request_id, lock=True), body.comment, utc_now_naive())
    await session.commit()
    return await _one(session, request_id, actor)


@router.post("/requests/{request_id}/comments/{comment_id}/resolve", response_model=RequestView)
async def resolve_comment(request_id: uuid.UUID, comment_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> RequestView:
    await service.resolve(session, request_id, comment_id)
    await session.commit()
    return await _one(session, request_id, actor)


@router.post("/requests/{request_id}/done", response_model=RequestView)
async def mark_done(request_id: uuid.UUID, body: Done, session: DbSession, actor: CurrentActor) -> RequestView:
    """Mark done after changing the budget BY HAND in the ad platform: type the new figure. The CRM never changes a platform budget. Only the people named for budget changes (and the marketing admin) may."""
    from gtm.modules.lead_scoring import access as roles

    await roles.require(session, actor, "budget_change")
    await service.mark_done(session, actor, await service.get_request(session, request_id, lock=True), body.new_amount, utc_now_naive())
    await session.commit()
    return await _one(session, request_id, actor)
