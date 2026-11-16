"""The leads marketing added in a range, each with how far it got: assigned, touched, demo, won.

"Added" is when the account entered Marketing Inbound (``marketing_added_at``,
else its creation). A touch counts only after that. Demo and won steps use the
account's stage milestones, the ones Sales Analytics reads, and mean "got at
least this far", so the funnel never narrows the wrong way.

A shared account (a regular account with a marketing prospect) counts as a lead
too, worked by its own marketing AE and SDR; only its marketing prospects' touches
count as the pickup, as in the classic 24-hour reminder, and only its marketing
deals' stages reached since the lead came in count as demo and won.
"""
from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import and_, case, exists, func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from gtm.modules.deals.filters import marketing_parts
from gtm.modules.marketing import channels
from gtm.modules.marketing.tables import activities, companies, contacts, deal_contacts, deals, meetings, milestones, reminders
from gtm.modules.marketing.vocabulary import PICKUP_WINDOW, TOUCHES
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
    meeting: bool
    shared: bool = False
    attribution: dict = field(default_factory=dict)

    @property
    def hours_to_first_touch(self) -> float | None:
        """Hours from the lead arriving in the CRM to the first outbound touch (the clock the funnel's first-touch step uses)."""
        if not self.first_touch_at:
            return None
        return max((self.first_touch_at - self.added_at).total_seconds() / 3600, 0.0)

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


def marketing_only() -> ColumnElement:
    return companies.c.lead_origin == "marketing"


def marketing_deal(deal) -> ColumnElement:
    """A marketing deal: flagged as one, on a marketing-only account, or on a shared account and tied to a prospect with
    the marketing mark (main's Overall Performance rule). A shared account keeps its sourcing deals."""
    link, person = deal_contacts.alias("deal_links"), contacts.alias("deal_people")
    with_marketing_person = exists(
        select(1).select_from(link.join(person, person.c.id == link.c.contact_id)).where(link.c.deal_id == deal.c.id, person.c.lead_origin == "marketing")
    )
    return or_(deal.c.is_marketing_lead.is_(True), marketing_only(), and_(companies.c.marketing_shared_at.is_not(None), with_marketing_person))


def _first_touch(start: ColumnElement) -> ColumnElement:
    c, a = companies, activities
    on_people = contacts.alias("touched_people")
    on_deals = deals.alias("touched_deals")
    # On a shared account the sourcing team's prospects and deals aren't marketing's lead: only marketing ones count.
    lead_people = or_(marketing_only(), on_people.c.lead_origin == "marketing")
    by_people = (
        select(func.min(a.c.created_at)).select_from(a.join(on_people, on_people.c.id == a.c.contact_id))
        .where(on_people.c.company_id == c.c.id, lead_people, a.c.type.in_(TOUCHES), a.c.created_at >= start).correlate(c).scalar_subquery()
    )  # fmt: skip
    by_deals = (
        select(func.min(a.c.created_at)).select_from(a.join(on_deals, on_deals.c.id == a.c.deal_id))
        .where(on_deals.c.company_id == c.c.id, on_deals.c.deleted_at.is_(None), marketing_deal(on_deals), a.c.type.in_(TOUCHES),
               a.c.created_at >= start)
        .correlate(c).scalar_subquery()
    )  # fmt: skip
    return func.least(by_people, by_deals)


def _reached(*keys: str) -> ColumnElement:
    """Got at least this far. A shared account's sourcing team had worked it before marketing's lead came in, so there
    only a marketing deal's stages, reached since the lead was added, are marketing's."""
    m, deal = milestones, deals.alias("reached_deals")
    marketings = and_(m.c.first_reached_at >= added_at(), marketing_deal(deal))
    return exists(
        select(1).select_from(m.outerjoin(deal, deal.c.id == m.c.deal_id))
        .where(m.c.company_id == companies.c.id, m.c.milestone_key.in_(keys), or_(marketing_only(), marketings))
    )  # fmt: skip


def _has_meeting(start: ColumnElement) -> ColumnElement:
    """A first meeting booked or held for the account after the lead was added: any meeting that isn't cancelled or internal."""
    m = meetings
    return exists(
        select(1).where(
            m.c.company_id == companies.c.id, m.c.scheduled_at >= start, m.c.status != "cancelled", func.coalesce(m.c.is_internal, False).is_(False),
            func.coalesce(m.c.workspace, "sales") == "sales",
        )
    )  # fmt: skip


async def leads(session: AsyncSession, days: int) -> list[Lead]:
    c, r = companies, reminders
    start = added_at()
    # The marketing pair: a marketing-only account's own AE and SDR, a shared account's marketing AE and SDR.
    sdr = case((marketing_only(), c.c.sdr_id), else_=c.c.marketing_sdr_id)
    owner = case((marketing_only(), c.c.assigned_to_id), else_=c.c.marketing_ae_id)
    stmt = select(
        c.c.id, c.c.name, func.coalesce(func.trim(c.c.marketing_channel), ""), start, sdr, owner,
        select(func.max(r.c.assigned_at)).where(r.c.company_id == c.c.id).scalar_subquery(),
        _first_touch(start),
        exists().where(r.c.company_id == c.c.id, r.c.status == "sent"),
        # At least this far: a deal opened straight at Demo done still had its demo scheduled.
        _reached("demo_scheduled", "demo_done", "closed_won"), _reached("demo_done", "closed_won"), _reached("closed_won"),
        _has_meeting(start),
        ~func.coalesce(marketing_only(), False), func.coalesce(c.c.marketing_attribution, text("'{}'::jsonb")),
    ).where(or_(marketing_only(), c.c.marketing_shared_at.is_not(None)), c.c.deleted_at.is_(None))  # fmt: skip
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
    """Labels from the marketing channel list (removed channels too), so a renamed channel reads the same everywhere."""
    sources = await channels.labels(session)

    def label(value: str) -> str:
        base, detail = marketing_parts(value)
        if not value:
            return "Unspecified"
        if base == "events":
            return f"Event: {detail.strip()}" if detail.strip() else sources.get("events", "Events")
        if base == "other":
            return detail.strip() or sources.get("other", "Other")
        # A channel's own option: "LinkedIn Ads · Q4 Lead Gen".
        return f"{sources.get(base, base)} · {detail.strip()}" if detail.strip() else sources.get(base, base)

    return label
