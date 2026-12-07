"""Budget and approvals. A writer raises a change request; a marketing admin (the Reviewer) sends it back with a comment or approves it; one that would take the year over the annual plan then waits for the CEO, who approves, rejects or asks a question;
an approved one is Ready to do, and the person who changes the budget BY HAND in the ad platform marks it done with the new figure, which updates the month. Nothing here ever changes a platform budget."""
from __future__ import annotations

import re
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_budget.models import BudgetCommentRecord as Comment
from gtm.modules.marketing_budget.models import BudgetLineRecord as Line
from gtm.modules.marketing_budget.models import BudgetPlanRecord as Plan
from gtm.modules.marketing_budget.models import BudgetRequestRecord as Request
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable

MONTH = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
EDITABLE = ("draft", "sent_back")


def clean_month(month: str) -> str:
    if not MONTH.match(month or ""):
        raise Unprocessable("A month is written like 2026-12.")
    return month


def money(value: Decimal | float | int | str) -> Decimal:
    try:
        amount = Decimal(str(value)).quantize(Decimal("0.01"))
    except Exception as error:  # noqa: BLE001 - any unreadable number is the same refusal
        raise Unprocessable("An amount is a number.") from error
    if amount < 0 or amount > Decimal("1000000000"):
        raise Unprocessable("An amount is zero or more, and below a billion.")
    return amount


def fiscal_year_of(month: str, start_month: int) -> str:
    year, m = int(month[:4]), int(month[5:])
    first = year if m >= start_month else year - 1
    return f"FY{first % 100:02d}-{(first + 1) % 100:02d}"


def months_of(fiscal_year: str, start_month: int) -> list[str]:
    first = 2000 + int(fiscal_year[2:4])
    return [f"{first + (start_month - 1 + i) // 12}-{(start_month - 1 + i) % 12 + 1:02d}" for i in range(12)]


async def get_request(session: AsyncSession, request_id: uuid.UUID, *, lock: bool = False) -> Request:
    row = await session.get(Request, request_id, with_for_update=lock)
    if row is None:
        raise NotFound("That request doesn't exist.")
    return row


async def line_amount(session: AsyncSession, channel: str, month: str) -> Decimal:
    found = await session.scalar(select(Line.amount).where(Line.channel == channel, Line.month == month))
    return found if found is not None else Decimal("0.00")


async def set_line(session: AsyncSession, channel: str, month: str, amount: Decimal, actor_id: uuid.UUID | None, now: datetime, currency: str = "USD") -> Line:
    row = await session.scalar(select(Line).where(Line.channel == channel, Line.month == month))
    if row is None:
        row = Line(id=uuid.uuid4(), channel=channel, month=month, amount=amount, currency=currency)
        session.add(row)
    row.amount, row.updated_by_id, row.updated_at = amount, actor_id, now
    await session.flush()
    return row


async def year_total(session: AsyncSession, plan: Plan, month: str, *, change: Decimal = Decimal("0")) -> Decimal:
    """What the plan's fiscal year holds now across every channel, plus a change to one month."""
    label = fiscal_year_of(month, plan.start_month)
    months = months_of(label, plan.start_month)
    now = (await session.scalar(select(func.coalesce(func.sum(Line.amount), 0)).where(Line.month.in_(months)))) or Decimal("0")
    return Decimal(now) + change


async def plan_for(session: AsyncSession, month: str) -> Plan | None:
    plans = list((await session.scalars(select(Plan))).all())
    return next((p for p in plans if fiscal_year_of(month, p.start_month) == p.fiscal_year), None)


async def add_comment(session: AsyncSession, request: Request, actor: Actor, kind: str, body: str, now: datetime, *, open_: bool = False) -> Comment:
    text = " ".join((body or "").split())
    if not text:
        raise Unprocessable("A comment needs some words.")
    row = Comment(id=uuid.uuid4(), request_id=request.id, author_id=actor.user_id, kind=kind, body=text[:2000], open=open_, at=now)
    session.add(row)
    await session.flush()
    return row


async def open_comments(session: AsyncSession, request_id: uuid.UUID) -> int:
    return int(await session.scalar(select(func.count()).select_from(Comment).where(Comment.request_id == request_id, Comment.kind == "comment", Comment.open.is_(True))) or 0)


async def create(session: AsyncSession, actor: Actor, channel: str, month: str, to_amount: Decimal, reason: str, now: datetime) -> Request:
    channel = " ".join((channel or "").split())
    if not channel:
        raise Unprocessable("Pick the channel.")
    month = clean_month(month)
    why = " ".join((reason or "").split())
    if not why:
        raise Unprocessable("Say why: a budget request needs a reason.")
    current = await line_amount(session, channel, month)
    if money(to_amount) == current:
        raise Unprocessable("That is the budget already: change the amount.")
    row = Request(id=uuid.uuid4(), channel=channel, month=month, from_amount=current, to_amount=money(to_amount), reason=why[:2000], status="draft", created_by_id=actor.user_id, created_at=now)
    session.add(row)
    await session.flush()
    return row


async def edit(session: AsyncSession, actor: Actor, request: Request, to_amount: Decimal | None, reason: str | None, is_admin: bool) -> Request:
    if request.status not in EDITABLE:
        raise Conflict("Only a draft or a request that was sent back can be changed.")
    if request.created_by_id != actor.user_id and not is_admin:
        raise Forbidden("Only the person who wrote the request can change it.")
    if to_amount is not None:
        request.to_amount = money(to_amount)
        request.from_amount = await line_amount(session, request.channel, request.month)
    if reason is not None:
        why = " ".join(reason.split())
        if not why:
            raise Unprocessable("Say why: a budget request needs a reason.")
        request.reason = why[:2000]
    await session.flush()
    return request


async def submit(session: AsyncSession, actor: Actor, request: Request, now: datetime, is_admin: bool) -> Request:
    if request.status not in EDITABLE:
        raise Conflict("This request was already submitted.")
    if request.created_by_id != actor.user_id and not is_admin:
        raise Forbidden("Only the person who wrote the request can send it for review.")
    request.status, request.submitted_at = "to_review", now
    await session.flush()
    from gtm.modules import demand_nudges

    await demand_nudges.budget_submitted(session, request, actor.name, now)
    return request


def _not_own(actor: Actor, request: Request) -> None:
    if request.created_by_id is not None and request.created_by_id == actor.user_id and actor.role != "ceo":
        raise Forbidden("A request is decided by someone other than the person who wrote it.")


async def send_back(session: AsyncSession, actor: Actor, request: Request, comment: str, now: datetime) -> Request:
    if request.status != "to_review":
        raise Conflict("Only a request waiting for review can be sent back.")
    _not_own(actor, request)
    await add_comment(session, request, actor, "send_back", comment, now)
    request.status, request.decided_by_id, request.decided_at = "sent_back", actor.user_id, now
    await session.flush()
    from gtm.modules import demand_nudges

    await demand_nudges.budget_writer(session, request, "budget_sent_back", f"Sent back by {actor.name}: {request.channel}, {request.month}", comment, now)
    return request


async def approve(session: AsyncSession, actor: Actor, request: Request, now: datetime, *, anyway: bool = False) -> Request:
    """The Reviewer's approval. Open comments ask first ("approve anyway"). A request that takes the year over the annual plan goes on to the CEO."""
    if request.status != "to_review":
        raise Conflict("Only a request waiting for review can be approved.")
    _not_own(actor, request)
    left = await open_comments(session, request.id)
    if left and not anyway:
        raise Conflict(f"{left} comment{' is' if left == 1 else 's are'} still open: approve anyway?")
    plan = await plan_for(session, request.month)
    request.above_plan = bool(plan is not None and await year_total(session, plan, request.month, change=request.to_amount - await line_amount(session, request.channel, request.month)) > plan.annual_total)
    request.status, request.decided_by_id, request.decided_at = ("to_ceo" if request.above_plan and actor.role != "ceo" else "ready_to_do"), actor.user_id, now
    await add_comment(session, request, actor, "approve", "Approved" + (" (above the annual plan: waiting for the CEO)." if request.status == "to_ceo" else "."), now)
    await session.flush()
    from gtm.modules import demand_nudges

    await (demand_nudges.budget_to_ceo(session, request, now) if request.status == "to_ceo" else demand_nudges.budget_ready(session, request, now))
    return request


async def ceo_decide(session: AsyncSession, actor: Actor, request: Request, action: str, comment: str | None, now: datetime) -> Request:
    """Above the annual plan, the CEO approves, rejects or asks a question. A rejection and a question need words."""
    if actor.role != "ceo":
        raise Forbidden("Only the CEO decides a request above the annual plan.")
    if request.status not in ("to_ceo", "asked"):
        raise Conflict("This request is not waiting for the CEO.")
    if action == "approve":
        request.status = "ready_to_do"
        await add_comment(session, request, actor, "approve", comment or "Approved by the CEO.", now)
    elif action == "reject":
        await add_comment(session, request, actor, "reject", comment or "", now)
        request.status = "rejected"
    elif action == "ask":
        await add_comment(session, request, actor, "question", comment or "", now)
        request.status = "asked"
    else:
        raise Unprocessable("The CEO approves, rejects or asks a question.")
    request.decided_by_id, request.decided_at = actor.user_id, now
    await session.flush()
    from gtm.modules import demand_nudges

    if action == "approve":
        await demand_nudges.budget_ready(session, request, now)
    elif action == "ask":
        await demand_nudges.budget_writer(session, request, "budget_asked", f"The CEO asked a question: {request.channel}, {request.month}", comment, now)
    else:
        await demand_nudges.budget_writer(session, request, "budget_sent_back", f"Rejected by the CEO: {request.channel}, {request.month}", comment, now)
    return request


async def comment(session: AsyncSession, actor: Actor, request: Request, body: str, now: datetime) -> Comment:
    """A plain comment stays open until someone resolves it. The writer answering the CEO's question puts the request back on the CEO's list."""
    if request.status == "asked" and request.created_by_id == actor.user_id:
        row = await add_comment(session, request, actor, "answer", body, now)
        request.status = "to_ceo"
        await session.flush()
        from gtm.modules import demand_nudges

        await demand_nudges.budget_to_ceo(session, request, now)
        return row
    return await add_comment(session, request, actor, "comment", body, now, open_=True)


async def resolve(session: AsyncSession, request_id: uuid.UUID, comment_id: uuid.UUID) -> Comment:
    row = await session.get(Comment, comment_id)
    if row is None or row.request_id != request_id:
        raise NotFound("That comment doesn't exist.")
    row.open = False
    await session.flush()
    return row


async def mark_done(session: AsyncSession, actor: Actor, request: Request, new_amount: Decimal, now: datetime) -> Request:
    """Done by hand in the ad platform: the person types the new figure, and the month's budget becomes it."""
    if request.status != "ready_to_do":
        raise Conflict("Only an approved request can be marked done.")
    request.done_amount, request.done_by_id, request.done_at, request.status = money(new_amount), actor.user_id, now, "done"
    await set_line(session, request.channel, request.month, request.done_amount, actor.user_id, now, request.currency)
    await add_comment(session, request, actor, "done", f"Done in the ad platform: the new budget is {request.done_amount}.", now)
    await session.flush()
    return request
