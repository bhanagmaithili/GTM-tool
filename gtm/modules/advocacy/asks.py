"""Advocacy asks: who may do what, the cool-down between asks to one customer (enforced here, not in the page), and the weekly outcome report. Nothing is sent."""
from __future__ import annotations

import uuid
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.advocacy import permissions
from gtm.modules.advocacy.models import AdvocacyAskRecord as Ask
from gtm.modules.advocacy.schemas import AdvocacyAsk, AskEligibility, AskReport, AskWeek, AdvocacyCustomerRef
from gtm.modules.marketing.tables import companies
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef

OPEN = ("asked",)
# Where an open ask may go next: a quiet one can still be answered later; a declined or finished one is final.
NEXT = {"asked": ("agreed", "declined", "no_response"), "no_response": ("agreed", "declined"), "agreed": ("done",), "declined": (), "done": ()}


async def cooldown_days(session: AsyncSession) -> int:
    return (await permissions.settings(session)).ask_cooldown_days


def may_record(actor: Actor, ask: Ask) -> bool:
    """The person who asked, or an admin, while the ask can still move."""
    return bool(NEXT[ask.status]) and (actor.is_admin or actor.user_id == ask.asked_by_id)


async def get(session: AsyncSession, ask_id: uuid.UUID) -> Ask:
    ask = await session.get(Ask, ask_id)
    if ask is None:
        raise NotFound("That ask doesn't exist.")
    return ask


async def items(session: AsyncSession, actor: Actor, asks: list[Ask]) -> list[AdvocacyAsk]:
    days = await cooldown_days(session)
    names = {r.id: r.name for r in (await session.execute(select(companies.c.id, companies.c.name).where(companies.c.id.in_({a.account_id for a in asks})))).all()} if asks else {}
    ids = {a.asked_by_id for a in asks if a.asked_by_id}
    people = {u.id: u for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_(ids)))).all()} if ids else {}
    return [AdvocacyAsk(
        id=a.id, account=AdvocacyCustomerRef(id=a.account_id, name=names.get(a.account_id, "An account")), kind=a.kind, status=a.status,
        asked_by=PersonRef(id=a.asked_by_id, name=people[a.asked_by_id].name) if a.asked_by_id in people else None, asked_on=a.asked_on, contact_name=a.contact_name, note=a.note,
        outcome_note=a.outcome_note, outcome_on=a.outcome_on, next_ask_allowed_on=a.asked_on + timedelta(days=days) if days else None, can_record=may_record(actor, a)) for a in asks]  # fmt: skip


async def eligibility(session: AsyncSession, account_id: uuid.UUID, today: date | None = None) -> AskEligibility:
    """May this customer be asked today? Not within the cool-down of the last ask (whatever its kind and however it ended)."""
    days = await cooldown_days(session)
    last = (await session.scalars(select(Ask).where(Ask.account_id == account_id).order_by(Ask.asked_on.desc(), Ask.created_at.desc()).limit(1))).first()
    if last is None:
        return AskEligibility(ok=True)
    by = await session.get(UserRecord, last.asked_by_id) if last.asked_by_id else None
    who = PersonRef(id=by.id, name=by.name) if by else None
    if not days:
        return AskEligibility(ok=True, last_asked_on=last.asked_on, last_asked_by=who)
    allowed = last.asked_on + timedelta(days=days)
    if (today or permissions.today()) >= allowed:
        return AskEligibility(ok=True, last_asked_on=last.asked_on, last_asked_by=who, next_allowed_on=allowed)
    return AskEligibility(ok=False, last_asked_on=last.asked_on, last_asked_by=who, next_allowed_on=allowed,
                          reason=f"This customer was asked on {last.asked_on:%d %b %Y}{f' by {who.name}' if who else ''}. The next ask is allowed from {allowed:%d %b %Y} ({days}-day rule).")  # fmt: skip


async def need_allowed(session: AsyncSession, account_id: uuid.UUID) -> None:
    check = await eligibility(session, account_id)
    if not check.ok:
        raise Conflict(check.reason or "This customer was asked too recently.")


def need_past(day: date) -> date:
    if day > permissions.today():
        raise Unprocessable("An ask can't be dated in the future.")
    return day


def need_move(ask: Ask, to: str) -> None:
    if to not in NEXT[ask.status]:
        raise Conflict(f"An ask that is {ask.status.replace('_', ' ')} can't become {to.replace('_', ' ')}.")


def need_may_record(actor: Actor, ask: Ask) -> None:
    if not (actor.is_admin or actor.user_id == ask.asked_by_id):
        raise Forbidden("Only the person who asked, or an admin, records how an ask ended.")


async def report(session: AsyncSession, weeks: int, today: date | None = None) -> AskReport:
    """Asks per week (Monday start) and how each ended so far, newest week first, empty weeks included."""
    now = today or permissions.today()
    this_monday = now - timedelta(days=now.weekday())
    first = this_monday - timedelta(weeks=weeks - 1)
    week = func.date_trunc("week", Ask.asked_on).label("week")
    rows = (await session.execute(select(week, Ask.status, func.count()).where(Ask.asked_on >= first).group_by(week, Ask.status))).all()
    counts: dict[date, dict[str, int]] = {}
    for start, status, n in rows:
        counts.setdefault(start.date() if hasattr(start, "date") else start, {})[status] = n
    out = []
    for i in range(weeks):
        start = this_monday - timedelta(weeks=i)
        c = counts.get(start, {})
        out.append(AskWeek(week_start=start, asked=sum(c.values()), agreed=c.get("agreed", 0), declined=c.get("declined", 0), no_response=c.get("no_response", 0), done=c.get("done", 0), still_open=c.get("asked", 0)))
    return AskReport(weeks=out)
