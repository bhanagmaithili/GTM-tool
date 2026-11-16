"""Community cards: who may do what, the owner's Marketing task, Mark as answered (a link to the reply is required) and the weekly answered count. Nothing is posted or sent."""
from __future__ import annotations

import uuid
from datetime import date, timedelta
from urllib.parse import urlparse

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.community_cards.models import CommunityCardRecord as Card
from gtm.modules.community_cards.schemas import CardAccount, CardSummary, CardWeek, CommunityCard
from gtm.modules.marketing.tables import companies
from gtm.modules.tasks.repo import tasks
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive


def require_marketing(actor: Actor) -> None:
    """Every community-card endpoint starts here: the Marketing team (and admins), never Sales or Partnerships."""
    if not actor.can("marketing_workspace"):
        raise Forbidden("Community cards are for the Marketing team.")


def tidy(value: str | None) -> str | None:
    return (value or "").strip() or None


def web_link(value: str, what: str) -> str:
    """A card's links are web links: nothing else is stored, so nothing odd is ever rendered as a link."""
    url = value.strip()
    parts = urlparse(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise Unprocessable(f"{what} must be a web link starting with http:// or https://.")
    return url


def may_change(actor: Actor, card: Card) -> bool:
    return card.status == "new" and (actor.is_admin or actor.user_id == card.owner_id)


def need_may_change(actor: Actor, card: Card) -> None:
    if card.status != "new":
        raise Conflict("That card is already closed.")
    if not may_change(actor, card):
        raise Forbidden("Only its owner or an admin can change it.")


async def get(session: AsyncSession, card_id: uuid.UUID) -> Card:
    card = await session.get(Card, card_id)
    if card is None:
        raise NotFound("That card doesn't exist.")
    return card


async def need_user(session: AsyncSession, user_id: uuid.UUID) -> None:
    if await session.scalar(select(UserRecord.id).where(UserRecord.id == user_id, UserRecord.is_active.is_(True))) is None:
        raise NotFound("That person isn't a user.")


async def need_account(session: AsyncSession, account_id: uuid.UUID) -> None:
    if await session.scalar(select(companies.c.id).where(companies.c.id == account_id, companies.c.deleted_at.is_(None))) is None:
        raise NotFound("That account doesn't exist.")


async def items(session: AsyncSession, actor: Actor, cards: list[Card]) -> list[CommunityCard]:
    ids = {u for c in cards for u in (c.owner_id, c.answered_by_id) if u}
    people = {u.id: u for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_(ids)))).all()} if ids else {}
    accounts = {a for a in (c.account_id for c in cards) if a}
    names = {r.id: r.name for r in (await session.execute(select(companies.c.id, companies.c.name).where(companies.c.id.in_(accounts)))).all()} if accounts else {}
    from gtm.modules.community_watch import answer_check

    off = await answer_check.is_off(session) if any(c.status == "answered" for c in cards) else True
    person = lambda uid: PersonRef(id=uid, name=people[uid].name) if uid in people else None  # noqa: E731
    return [CommunityCard(
        id=c.id, platform=c.platform, thread_url=c.thread_url, asked_by_name=c.asked_by_name, question=c.question, suggested_reply=c.suggested_reply, owner=person(c.owner_id),
        account=CardAccount(id=c.account_id, name=names.get(c.account_id, "An account")) if c.account_id else None, status=c.status, answer_url=c.answer_url, answered_at=c.answered_at,
        answered_by=person(c.answered_by_id), skip_reason=c.skip_reason, task_id=c.task_id, check_status=c.verify_status or "not_checked", check_label=answer_check.label(c, off), created_at=c.created_at, can_change=may_change(actor, c)) for c in cards]  # fmt: skip


def _title(card: Card) -> str:
    text = " ".join(card.question.split())
    return f"Answer on {card.platform.capitalize()}: {text[:90]}{'…' if len(text) > 90 else ''}"


async def open_task(session: AsyncSession, card: Card, actor: Actor | None) -> None:
    """The owner's Marketing task for the card, so it shows in My day and Tasks like any other. Marketing workspace only."""
    task_id, now = uuid.uuid4(), utc_now_naive()
    await session.execute(tasks.insert().values(
        id=task_id, entity_type="marketing", entity_id=task_id, task_type="manual", title=_title(card), description=f"{card.thread_url}\n\n{card.question}"[:5000], status="open", priority="medium",
        source="community", assigned_to_id=card.owner_id, created_by_id=actor.user_id if actor else None, created_at=now, updated_at=now, workspace=workspace.MARKETING))  # fmt: skip
    card.task_id = task_id


async def close_task(session: AsyncSession, card: Card, status: str) -> None:
    if card.task_id:
        now = utc_now_naive()
        await session.execute(tasks.update().where(tasks.c.id == card.task_id, tasks.c.status == "open").values(status="done", completed_at=now, updated_at=now))


def week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())


async def summary(session: AsyncSession, weeks: int = 8) -> CardSummary:
    this = week_start(utc_now_naive().date())
    since = this - timedelta(weeks=weeks - 1)
    week = func.date_trunc("week", Card.answered_at)
    rows = (await session.execute(select(week, func.count()).where(Card.status == "answered", Card.answered_at >= since).group_by(week))).all()
    counts = {r[0].date(): r[1] for r in rows}
    opened = await session.scalar(select(func.count()).select_from(Card).where(Card.status == "new"))
    from gtm.modules.community_watch import answer_check

    checked = {w.week_start: w.verified for w in (await answer_check.weekly_counts(session, weeks)).weeks}
    series = [CardWeek(week_start=this - timedelta(weeks=i), answered=counts.get(this - timedelta(weeks=i), 0), verified=checked.get(this - timedelta(weeks=i), 0)) for i in range(weeks)]
    return CardSummary(open=opened or 0, answered_this_week=series[0].answered, weeks=series)
