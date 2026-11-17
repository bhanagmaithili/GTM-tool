"""Merge fields for a sequence started from an event (E47-1): the event's name, dates, stand and pass offer, and the person's last touch and their company's deal topic.

An enrollment started from an event page carries its ``event_id``; any other enrollment gets none of these values, so a step that uses one is held back by the
usual "never sent with a blank merge field" rule instead of going out with the words missing. Nothing here sends anything.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events.accounts_match import open_deals_for_account
from gtm.modules.events.models import EventRecord
from gtm.modules.prospects.models import ProspectRecord


def dates_text(start: date | None, end: date | None) -> str:
    """'1-3 Dec 2026', '30 Nov - 2 Dec 2026', or one day; empty when the event has no date."""
    if start is None:
        return ""
    if end is None or end == start:
        return f"{start.day} {start:%b %Y}"
    if (start.year, start.month) == (end.year, end.month):
        return f"{start.day}-{end.day} {end:%b %Y}"
    return f"{start.day} {start:%b} - {end.day} {end:%b %Y}"


def touch_text(at: datetime | None, channel: str | None) -> str:
    if at is None:
        return ""
    return f"{at.day} {at:%b %Y}" + (f" ({channel})" if channel else "")


def topic_of(deal_name: str | None) -> str:
    """A deal is named 'Acme - Beacon': the topic is the part after the company, else the whole name."""
    name = (deal_name or "").strip()
    return name.split(" - ", 1)[1].strip() if " - " in name else name


async def fill(session: AsyncSession, enrollment: Any, values: dict[str, str]) -> dict[str, str]:
    """``values`` with the event fields added when the enrollment came from an event; otherwise returned as it is (the event fields stay blank)."""
    event_id: uuid.UUID | None = getattr(enrollment, "event_id", None)
    out = {**values}
    if event_id is None:
        return out
    event = await session.get(EventRecord, event_id)
    contact = (
        await session.get(ProspectRecord, enrollment.contact_id) if getattr(enrollment, "contact_id", None) else None
    )
    deal = (
        (await open_deals_for_account(session, [contact.company_id])).get(contact.company_id)
        if contact is not None and contact.company_id
        else None
    )
    if event is not None:
        out.update(
            event_name=event.name or "",
            event_dates=dates_text(event.date_start, event.date_end),
            event_stand=(event.stand or "").strip(),
            event_pass_offer=(event.pass_offer or "").strip(),
        )
    if contact is not None:
        out["last_touch"] = touch_text(contact.last_touched_at, contact.last_channel)
    out["deal_topic"] = topic_of(deal.name) if deal is not None else ""
    return out
