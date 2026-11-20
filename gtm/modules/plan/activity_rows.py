"""The activity behind a Quota figure: what Dials and Touches count, listed.

The card's numbers come from ``activity.load``, which is the Activity tab's own pass (``analytics.reach``), and this lists that pass's lines
(``reach.Work.events``), so a figure is the length of its list and the Quota tab shows the same number as Activity for the same person and period.

- dials: every call the rep made (the card's "dials"); connected_calls: those that connected.
- emails: the sends counted for the rep, manual and Instantly.
- linkedin: the LinkedIn connection requests and messages the rep sent (WhatsApp is not captured anywhere, so it is not counted).
- touches: emails, calls and LinkedIn together (the card's "touches").
- responded: one line per person who answered (a connected call, an email back or a LinkedIn reply), with what they wrote; email_replies and linkedin_replies are the parts.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field
from sqlalchemy import String, column, func, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.plan import service
from gtm.modules.accounts import touch_owners
from gtm.modules.analytics import drill
from gtm.modules.analytics import reach as reach_rules
from gtm.modules.analytics.vocabulary import load_stages
from gtm.modules.plan import activity as plan_activity
from gtm.modules.reports import activity_report, calls, mail
from gtm.platform import workspace
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden

CAP = 200
Kind = Literal["dials", "connected_calls", "touches", "emails", "linkedin", "responded", "email_replies", "linkedin_replies"]
Tone = Literal["positive", "negative"]
Channel = Literal["email", "linkedin", "call", "other"]

router = APIRouter(tags=["plan"])

_texts = table("activities", column("id", UUID), column("content", String))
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
    text: str | None = Field(None, description="What was written, in full (a LinkedIn message or reply, an email reply), shown when the line is opened. LinkedIn text is readable by anyone who can see the account (Rakesh, 20 Nov).")
    account_owner: str | None = Field(None, description="Who owns the account now (AE and SDR).")
    why: str | None = Field(None, description="Why this counts for the person: 'Account's AE', 'Account's SDR', 'Nobody owns the account'.")


class QuotaActivityRows(BaseModel):
    total: int = Field(description="How many rows match the search and channel: the 'N' in 'showing 200 of N'.")
    all_total: int = Field(description="How many rows the figure counts before any search or channel filter: the figure's own number.")
    offset: int
    limit: int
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
    text: str | None = None
    account_owner: str = ""
    why: str = ""


TEXT_CAP = 4000


def _text(value: object) -> str | None:
    """What was written, kept as written (line breaks and all), cut at ``TEXT_CAP``."""
    found = str(value or "").strip()
    return (found[: TEXT_CAP - 1] + "…") if len(found) > TEXT_CAP else (found or None)


def _line(value: object, limit: int = 140) -> str | None:
    text = " ".join(str(value or "").split())
    return (text[: limit - 1] + "…") if len(text) > limit else (text or None)


_WANTED: dict[str, tuple[str, ...]] = {
    "dials": ("call",), "connected_calls": ("call",), "emails": ("email",), "linkedin": ("linkedin_connect", "linkedin_message"),
    "touches": ("call", "email", "linkedin_connect", "linkedin_message"), "email_replies": ("email_reply",), "linkedin_replies": ("linkedin_reply",),
}  # fmt: skip


def channel_of(name: str) -> str:
    """The list's channel for an event: every LinkedIn touch is linkedin, every email line (sent, reply, bounce) is email."""
    return "linkedin" if name.startswith("linkedin") else "email" if name.startswith("email") else name


async def raws_of(session: AsyncSession, found: list[reach_rules.Event]) -> list[_Raw]:
    """The list's lines, each with what was written when the activity behind it holds text (a LinkedIn message, a reply)."""
    refs = list({event.ref for event in found if event.ref})
    said = {row.id: row.content for row in (await session.execute(select(_texts.c.id, func.left(_texts.c.content, 4001).label("content")).where(_texts.c.id.in_(refs)))).all()} if refs else {}
    return [_Raw(at=e.at, channel=channel_of(e.channel), kind="call" if e.channel == "call" else "send", contact_id=e.contact_id, deal_id=e.deal_id, person=_line(e.person, 80), subject=_line(e.subject), text=_text(said.get(e.ref)), outcome=e.outcome, why=e.why, account_owner=e.account_owner) for e in found]


async def raw_rows(session: AsyncSession, user_id: uuid.UUID, kind: Kind, start: datetime, end: datetime, tone: Tone | None = None) -> list[_Raw]:
    """Every row behind ``kind``'s figure for one person in [start, end), naive UTC, newest first: the lines of the Activity tab's pass (Touches and Dials: the pay gate's own rule while it keeps the old one)."""
    if kind in ("touches", "dials") and not plan_activity.PAY_GATE_USES_ACTIVITY_PASS:
        return await legacy_rows(session, user_id, kind, start, end)
    reach = await reach_rules.load(session, start, end, await load_stages(session), keep=user_id)
    work = reach.by_rep.get(user_id) or reach_rules.Work()
    found = drill.responded_lines(work) if kind == "responded" else [event for event in work.events if event.channel in _WANTED[kind] and (event.connected or kind != "connected_calls")]
    if tone:
        found = [event for event in found if event.contact_id in reach.people and (reach.positive({event.contact_id}) if tone == "positive" else reach.negative({event.contact_id}))]
    return await raws_of(session, sorted(found, key=lambda event: event.at, reverse=True))


async def legacy_rows(session: AsyncSession, user_id: uuid.UUID, kind: str, start: datetime, end: datetime) -> list[_Raw]:
    """Every row behind ``kind``'s figure for one person in [start, end), naive UTC, newest first."""
    rows: list[_Raw] = []
    owners = await touch_owners.touch_owners(session)
    if kind in ("touches", "emails"):
        index = await mail.index_of(session)
        for rep, row, bucket in mail.counted_sends(await mail.load_rows(session, start, end, False), index, owners):
            if rep == user_id:
                credit = owners.credit(rep, row.contact_id, row.deal_id)
                rows.append(_Raw(at=row.created_at, channel="email", kind=bucket, contact_id=row.contact_id, deal_id=row.deal_id,
                                 person=_line(row.email_to, 80), subject=_line(row.email_subject), why=credit.why, account_owner=credit.account_owner))  # fmt: skip
    if kind in ("touches", "dials"):
        for call in await calls.load(session, start, end, owners, False):
            if call.rep_id == user_id:
                rows.append(_Raw(at=call.at, channel="call", kind="call", contact_id=call.contact_id, deal_id=call.deal_id, outcome=call.disposition or call.outcome, why=call.why, account_owner=call.account_owner))
    if kind in ("touches", "linkedin"):
        for row in await activity_report.touch_rows(session, start, end, user_id, plan_activity.PLAN_CHANNELS, owners, False):
            rows.append(_Raw(at=row.created_at, channel=row.channel, kind="touch", contact_id=row.contact_id, deal_id=row.deal_id,
                             subject=_line(row.content), text=_text(row.content), outcome=_line(row.call_outcome, 60), why=row.why, account_owner=row.account_owner))  # fmt: skip
    return sorted(rows, key=lambda r: r.at, reverse=True)


async def _names(session: AsyncSession, rows: list[_Raw]) -> tuple[dict, dict, dict]:
    contact_ids = {r.contact_id for r in rows if r.contact_id}
    deal_ids = {r.deal_id for r in rows if r.deal_id}
    contacts = {c.id: c for c in (await session.execute(select(_contacts).where(_contacts.c.id.in_(contact_ids)))).all()} if contact_ids else {}
    deals = {d.id: d for d in (await session.execute(select(_deals).where(_deals.c.id.in_(deal_ids)))).all()} if deal_ids else {}
    company_ids = {c.company_id for c in contacts.values() if c.company_id} | {d.company_id for d in deals.values() if d.company_id}
    companies = {c.id: c.name for c in (await session.execute(select(_companies).where(_companies.c.id.in_(company_ids)))).all()} if company_ids else {}
    return contacts, deals, companies


def _channel_class(channel: str) -> str:
    return channel if channel in ("email", "linkedin", "call") else "other"


async def page(session: AsyncSession, rows: list[_Raw], *, q: str | None = None, channel: str | None = None, offset: int = 0, limit: int = CAP) -> QuotaActivityRows:
    """One page of a figure's rows: filtered by a search on the person's name or company and by channel, newest first.
    ``all_total`` is the figure's own number, ``total`` what matches, so a page can say "showing 200 of 800"."""
    contacts, deals, companies = await _names(session, rows)
    lines = []
    for row in rows:
        contact, deal = contacts.get(row.contact_id), deals.get(row.deal_id)
        name = " ".join(p for p in (contact.first_name, contact.last_name) if p) if contact else ""
        company = (contact.company_id if contact else None) or (deal.company_id if deal else None)
        account = companies.get(company) or (deal.name if deal else None)
        lines.append(QuotaActivityLine(at=row.at, channel=row.channel, kind=row.kind, person=name or row.person, account=account, subject=row.subject, outcome=row.outcome, text=row.text, account_owner=row.account_owner or None, why=row.why or None))
    needle = (q or "").strip().lower()
    if needle:
        lines = [line for line in lines if needle in f"{line.person or ''} {line.account or ''} {line.subject or ''} {line.text or ''}".lower()]
    if channel:
        lines = [line for line in lines if _channel_class(line.channel) == channel]
    return QuotaActivityRows(total=len(lines), all_total=len(rows), offset=offset, limit=limit, items=lines[offset : offset + limit])


async def listing(session: AsyncSession, user_id: uuid.UUID, kind: Kind, period: str, on: date | None, *, tone: Tone | None = None, q: str | None = None, channel: str | None = None, offset: int = 0, limit: int = CAP) -> QuotaActivityRows:
    ctx, _since = await service.context(session, on)
    start, end = service.bounds(ctx, on or ctx.today, period)
    return await page(session, await raw_rows(session, user_id, kind, start, end, tone), q=q, channel=channel, offset=offset, limit=limit)


@router.get("/people/{user_id}/activity-rows", response_model=QuotaActivityRows)
async def activity_rows(user_id: uuid.UUID, session: DbSession, actor: CurrentActor, kind: Kind = Query(...), period: Literal["month", "quarter"] = Query("month"),
                        on: date | None = Query(None, description="A day in the period."), q: str | None = Query(None, max_length=100, description="Search a person's name or company, a subject or the text."),
                        channel: Channel | None = None, tone: Tone | None = Query(None, description="Of the people who answered, those whose latest outcome is positive, or negative."),
                        offset: int = Query(0, ge=0), limit: int = Query(CAP, ge=1, le=CAP)) -> QuotaActivityRows:  # fmt: skip
    """What one figure on a person's Quota card counts, newest first (a page of 200 at most; ``all_total`` is the figure's own number, ``total`` what matches the search and channel). Same access as their scorecard."""
    if user_id != actor.user_id and not actor.can("view_team_scorecards"):
        raise Forbidden("Only admins and the Head of Sales see other people's scorecards.")
    return await listing(session, user_id, kind, period, on, tone=tone, q=q, channel=channel, offset=offset, limit=limit)
