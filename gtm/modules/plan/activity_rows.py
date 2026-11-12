"""The activity behind a Quota figure: what Dials and Touches count, listed.

The card's numbers come from ``activity.load`` (reports/mail.py, calls.py, activity_report.py). This lists the same rows through the
same rules (``mail.counted_sends``, ``calls.load``, ``activity_report.social_filter``), so a figure is the length of its list.

- dials: every call the rep made (the card's "dials").
- emails: the sends counted for the rep, manual and Instantly.
- linkedin: the LinkedIn touches the rep logged (WhatsApp is not captured anywhere, so it is not counted).
- touches: emails, calls and those touches together (the card's "touches").
"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import String, column, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.plan import service
from gtm.modules.plan.activity import PLAN_CHANNELS
from gtm.modules.reports import activity_report, calls, mail
from gtm.platform import workspace
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden

CAP = 200
Kind = Literal["dials", "touches", "emails", "linkedin"]

router = APIRouter(tags=["plan"])

_contacts = table("contacts", column("id", UUID), column("first_name", String), column("last_name", String), column("company_id", UUID))
_companies = table("companies", column("id", UUID), column("name", String))
_deals = workspace.table("deals", column("id", UUID), column("name", String), column("company_id", UUID))


class QuotaActivityLine(BaseModel):
    at: datetime
    channel: str
    kind: str
    person: str | None = None
    account: str | None = None
    subject: str | None = None
    outcome: str | None = None


class QuotaActivityRows(BaseModel):
    total: int
    items: list[QuotaActivityLine]


class _Raw(BaseModel):
    at: datetime
    channel: str
    kind: str
    contact_id: uuid.UUID | None = None
    deal_id: uuid.UUID | None = None
    person: str | None = None
    subject: str | None = None
    outcome: str | None = None


def _line(value: object, limit: int = 140) -> str | None:
    text = " ".join(str(value or "").split())
    return (text[: limit - 1] + "…") if len(text) > limit else (text or None)


async def raw_rows(session: AsyncSession, user_id: uuid.UUID, kind: Kind, start: datetime, end: datetime) -> list[_Raw]:
    """Every row behind ``kind``'s figure for one person in [start, end), naive UTC, newest first."""
    rows: list[_Raw] = []
    if kind in ("touches", "emails"):
        index = await mail.index_of(session)
        for rep, row, bucket in mail.counted_sends(await mail.load_rows(session, start, end), index):
            if rep == user_id:
                rows.append(_Raw(at=row.created_at, channel="email", kind=bucket, contact_id=row.contact_id, deal_id=row.deal_id,
                                 person=_line(row.email_to, 80), subject=_line(row.email_subject)))  # fmt: skip
    if kind in ("touches", "dials"):
        for call in await calls.load(session, start, end):
            if call.rep_id == user_id:
                rows.append(_Raw(at=call.at, channel="call", kind="call", contact_id=call.contact_id, deal_id=call.deal_id, outcome=call.disposition or call.outcome))
    if kind in ("touches", "linkedin"):
        for row in await activity_report.touch_rows(session, start, end, user_id, PLAN_CHANNELS):
            rows.append(_Raw(at=row.created_at, channel=row.channel, kind="touch", contact_id=row.contact_id, deal_id=row.deal_id,
                             subject=_line(row.content), outcome=_line(row.call_outcome, 60)))  # fmt: skip
    return sorted(rows, key=lambda r: r.at, reverse=True)


async def _names(session: AsyncSession, rows: list[_Raw]) -> tuple[dict, dict, dict]:
    contact_ids = {r.contact_id for r in rows if r.contact_id}
    deal_ids = {r.deal_id for r in rows if r.deal_id}
    contacts = {c.id: c for c in (await session.execute(select(_contacts).where(_contacts.c.id.in_(contact_ids)))).all()} if contact_ids else {}
    deals = {d.id: d for d in (await session.execute(select(_deals).where(_deals.c.id.in_(deal_ids)))).all()} if deal_ids else {}
    company_ids = {c.company_id for c in contacts.values() if c.company_id} | {d.company_id for d in deals.values() if d.company_id}
    companies = {c.id: c.name for c in (await session.execute(select(_companies).where(_companies.c.id.in_(company_ids)))).all()} if company_ids else {}
    return contacts, deals, companies


async def listing(session: AsyncSession, user_id: uuid.UUID, kind: Kind, period: str, on: date | None) -> QuotaActivityRows:
    ctx, _since = await service.context(session, on)
    start, end = service.bounds(ctx, on or ctx.today, period)
    rows = await raw_rows(session, user_id, kind, start, end)
    contacts, deals, companies = await _names(session, rows)
    items = []
    for row in rows[:CAP]:
        contact, deal = contacts.get(row.contact_id), deals.get(row.deal_id)
        name = " ".join(p for p in (contact.first_name, contact.last_name) if p) if contact else ""
        company = (contact.company_id if contact else None) or (deal.company_id if deal else None)
        account = companies.get(company) or (deal.name if deal else None)
        items.append(QuotaActivityLine(at=row.at, channel=row.channel, kind=row.kind, person=name or row.person, account=account, subject=row.subject, outcome=row.outcome))
    return QuotaActivityRows(total=len(rows), items=items)


@router.get("/people/{user_id}/activity-rows", response_model=QuotaActivityRows)
async def activity_rows(user_id: uuid.UUID, session: DbSession, actor: CurrentActor, kind: Kind = Query(...), period: Literal["month", "quarter"] = Query("month"),
                        on: date | None = Query(None, description="A day in the period.")) -> QuotaActivityRows:  # fmt: skip
    """What one figure on a person's Quota card counts, newest first (the first 200; ``total`` is the true count). Same access as their scorecard."""
    if user_id != actor.user_id and not actor.can("view_team_scorecards"):
        raise Forbidden("Only admins and the Head of Sales see other people's scorecards.")
    return await listing(session, user_id, kind, period, on)
