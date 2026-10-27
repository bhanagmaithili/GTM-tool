"""The leads marketing added in a range, each with how far it got: assigned, touched, demo, won.

"Added" is when the account entered Marketing Inbound (``marketing_added_at``,
else its creation). A touch counts only after that. Demo and won steps use the
account's stage milestones, the ones Sales Analytics reads, and mean "got at
least this far", so the funnel never narrows the wrong way.
"""
from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from gtm.modules.deals.filters import marketing_parts
from gtm.modules.deals.vocabulary import ENTITY as DEAL
from gtm.modules.marketing.tables import activities, companies, contacts, deals, milestones, reminders
from gtm.modules.marketing.vocabulary import PICKUP_WINDOW, TOUCHES
from gtm.platform import picklists
from gtm.platform.types import utc_now_naive


@dataclass(frozen=True)
class Lead:
    id: uuid.UUID
    name: str
    channel: str
    added_at: datetime
    sdr_id: uuid.UUID | None
    owner_id: uuid.UUID | None
    assigned_at: datetime | None
    first_touch_at: datetime | None
    nudged: bool
    demo_scheduled: bool
    demo_done: bool
    won: bool

    @property
    def assigned(self) -> bool:
        return bool(self.sdr_id or self.owner_id)

    def pickup(self, now: datetime) -> str:
        """picked_up once touched; else unassigned, or waiting/overdue against the pickup window since assignment."""
        if self.first_touch_at:
            return "picked_up"
        if not self.assigned:
            return "unassigned"
        return "overdue" if now - (self.assigned_at or self.added_at) >= PICKUP_WINDOW else "waiting"


def added_at() -> ColumnElement:
    return func.coalesce(companies.c.marketing_added_at, companies.c.created_at)


def since(days: int) -> datetime | None:
    return utc_now_naive() - timedelta(days=days) if days > 0 else None


def _first_touch(start: ColumnElement) -> ColumnElement:
    c, a = companies, activities
    on_people = contacts.alias("touched_people")
    on_deals = deals.alias("touched_deals")
    by_people = (
        select(func.min(a.c.created_at)).select_from(a.join(on_people, on_people.c.id == a.c.contact_id))
        .where(on_people.c.company_id == c.c.id, a.c.type.in_(TOUCHES), a.c.created_at >= start).correlate(c).scalar_subquery()
    )  # fmt: skip
    by_deals = (
        select(func.min(a.c.created_at)).select_from(a.join(on_deals, on_deals.c.id == a.c.deal_id))
        .where(on_deals.c.company_id == c.c.id, on_deals.c.deleted_at.is_(None), a.c.type.in_(TOUCHES), a.c.created_at >= start)
        .correlate(c).scalar_subquery()
    )  # fmt: skip
    return func.least(by_people, by_deals)


def _reached(*keys: str) -> ColumnElement:
    return exists().where(milestones.c.company_id == companies.c.id, milestones.c.milestone_key.in_(keys))


async def leads(session: AsyncSession, days: int) -> list[Lead]:
    c, r = companies, reminders
    start = added_at()
    stmt = select(
        c.c.id, c.c.name, func.coalesce(func.trim(c.c.marketing_channel), ""), start, c.c.sdr_id, c.c.assigned_to_id,
        select(func.max(r.c.assigned_at)).where(r.c.company_id == c.c.id).scalar_subquery(),
        _first_touch(start),
        exists().where(r.c.company_id == c.c.id, r.c.status == "sent"),
        # At least this far: a deal opened straight at Demo done still had its demo scheduled.
        _reached("demo_scheduled", "demo_done", "closed_won"), _reached("demo_done", "closed_won"), _reached("closed_won"),
    ).where(c.c.lead_origin == "marketing", c.c.deleted_at.is_(None))  # fmt: skip
    if (cutoff := since(days)) is not None:
        stmt = stmt.where(start >= cutoff)
    return [Lead(*row) for row in (await session.execute(stmt.order_by(start))).all()]


async def prospects_added(session: AsyncSession, days: int) -> int:
    p = contacts
    stmt = select(func.count()).select_from(p).where(p.c.lead_origin == "marketing")
    if (cutoff := since(days)) is not None:
        stmt = stmt.where(func.coalesce(p.c.marketing_added_at, p.c.created_at) >= cutoff)
    return int(await session.scalar(stmt) or 0)


async def channel_labels(session: AsyncSession) -> Callable[[str], str]:
    """Labels from the deals' marketing-source picklist, so a renamed source reads the same everywhere."""
    sources = {option.value: option.label for option in await picklists.options(session, DEAL, "marketing_source")}

    def label(value: str) -> str:
        base, detail = marketing_parts(value)
        if not value:
            return "Unspecified"
        if base == "events":
            return f"Event: {detail.strip()}" if detail.strip() else sources.get("events", "Events")
        if base == "other":
            return detail.strip() or sources.get("other", "Other")
        return sources.get(value, value)

    return label
