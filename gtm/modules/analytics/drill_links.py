"""The accounts, people, deals, calls and emails behind a figure on My numbers, for the list pages to show.

A link carries the measure, whose it is and the period; this works out the ids with ``drill.ids_for``, the rule the page's own count
uses, so the page a click opens lists exactly what the number counts. Someone else's figures are for those who may see every scorecard.
"""
from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.analytics import drill
from gtm.modules.analytics.vocabulary import load_stages
from gtm.modules.analytics.window import Window, analytics_settings, resolve, zone
from gtm.modules.plan.activity_rows import CAP, QuotaActivityLine, QuotaActivityRows, _line, _names, _Raw
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, Unprocessable


def allowed(actor: Actor, user_id: uuid.UUID | None) -> uuid.UUID:
    """Your own figures; anyone else's need the right to see every scorecard."""
    if user_id is not None and user_id != actor.user_id and not actor.can("view_team_scorecards"):
        raise Forbidden("Only admins and the Head of Sales see other people's scorecards.")
    return user_id or actor.user_id


async def window_of(session: AsyncSession, days: int, from_date: date | None, to_date: date | None) -> Window:
    return resolve(days, from_date, to_date, zone(await analytics_settings(session)))


async def drilled_ids(session: AsyncSession, actor: Actor, key: str, kind: drill.Kind, user_id: uuid.UUID | None, days: int, from_date: date | None, to_date: date | None) -> frozenset[uuid.UUID]:
    """The ids of one measure of My numbers for a person, for the page of this kind (accounts, people or deals)."""
    if drill.KINDS.get(key) != kind:
        raise Unprocessable(f"{key} is not a list of {kind}.")
    who = allowed(actor, user_id)
    person = await drill.who(session, who)
    window = await window_of(session, days, from_date, to_date)
    return frozenset(await drill.ids_for(session, key, window, await load_stages(session), me=who, role=person.role))


async def activity_rows(session: AsyncSession, actor: Actor, kind: drill.ActivityKind, user_id: uuid.UUID | None, window: Window) -> QuotaActivityRows:
    who = allowed(actor, user_id)
    found = await drill.events(session, kind, window, await load_stages(session), me=who)
    raws = [_Raw(at=e.at, channel=e.channel, kind="call" if e.channel == "call" else "send", contact_id=e.contact_id, deal_id=e.deal_id, person=_line(e.person, 80), subject=_line(e.subject), outcome=e.outcome) for e in found]
    contacts, deals, companies = await _names(session, raws[:CAP])
    items = []
    for row in raws[:CAP]:
        contact, deal = contacts.get(row.contact_id), deals.get(row.deal_id)
        name = " ".join(p for p in (contact.first_name, contact.last_name) if p) if contact else ""
        company = (contact.company_id if contact else None) or (deal.company_id if deal else None)
        items.append(QuotaActivityLine(at=row.at, channel=row.channel, kind=row.kind, person=name or row.person, account=companies.get(company) or (deal.name if deal else None), subject=row.subject, outcome=row.outcome))
    return QuotaActivityRows(total=len(raws), items=items)


async def optional_ids(session: AsyncSession, actor: Actor, kind: drill.Kind, key: str | None, user_id: uuid.UUID | None, days: int, from_date: date | None, to_date: date | None) -> frozenset[uuid.UUID] | None:
    """For a list page's filters: None without a ``drill`` link, else the ids it names (an empty set lists nothing)."""
    return await drilled_ids(session, actor, key, kind, user_id, days, from_date, to_date) if key else None
