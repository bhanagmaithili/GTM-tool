"""Whose clock a time is on. The calendar invite says when a meeting is. The prospect's zone comes from the contact, then the company's HQ, and Pacific only if neither's known."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.dealcycle.vocabulary import WATCH_TIMEZONE
from gtm.modules.deals.models import DealContactRecord, DealRecord
from gtm.modules.prospect_runs.vocabulary import PROSPECTING_KEY
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.prospects.timezones import infer_timezone_from_location

_PLACE_HEADER = re.compile(r"location|city|region|country|state|geography", re.I)


def known_zone(name: str | None) -> str | None:
    if not name:
        return None
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return None
    return name


def in_zone(moment: datetime, zone: str) -> datetime:
    """A naive UTC time on someone's own clock."""
    return moment.replace(tzinfo=timezone.utc).astimezone(ZoneInfo(zone))


def said_in(moment: datetime, zone: str) -> str:
    return f"{in_zone(moment, zone):%A %d %B at %H:%M} ({zone})"


def _location_of(contact: ProspectRecord) -> str | None:
    data = contact.enrichment_data if isinstance(contact.enrichment_data, dict) else {}
    found = (data.get(PROSPECTING_KEY) or {}).get("location") if isinstance(data.get(PROSPECTING_KEY), dict) else None
    if found:
        return str(found)
    extra = data.get("sheet_extra") if isinstance(data.get("sheet_extra"), dict) else {}
    return next((str(value) for header, value in extra.items() if value and _PLACE_HEADER.search(str(header))), None)


def zone_of_contact(contact: ProspectRecord) -> str | None:
    return known_zone(contact.timezone) or infer_timezone_from_location(_location_of(contact))


def _emails_of(attendees: Any) -> list[str]:
    return [str(item.get("email")).strip().lower() for item in (attendees if isinstance(attendees, list) else []) if isinstance(item, dict) and item.get("email")]


async def prospect_zone(session: AsyncSession, deal: DealRecord, attendees: Any = None) -> str:
    """Someone on the invite first, then anyone on the deal."""
    emails = _emails_of(attendees)
    on_deal = select(DealContactRecord.contact_id).where(DealContactRecord.deal_id == deal.id)
    people = (await session.scalars(select(ProspectRecord).where(or_(ProspectRecord.id.in_(on_deal), ProspectRecord.email.in_(emails or [""]))))).all()
    for person in sorted(people, key=lambda row: (row.email or "").lower() not in emails):
        zone = zone_of_contact(person)
        if zone:
            return zone
    account = await session.get(AccountRecord, deal.company_id) if deal.company_id else None
    return (infer_timezone_from_location(account.headquarters) if account is not None else None) or WATCH_TIMEZONE
