"""The Call button's tool, and starting a call with it (spec 54.3)."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.calling import aircall, records, route, settings
from gtm.modules.calling.schemas import CallRoute, DialOut
from gtm.modules.calling.vocabulary import AIRCALL, PHONE
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.prospects.timezones import location_of
from gtm.platform.errors import NotFound


async def _context(session: AsyncSession, user_id: uuid.UUID, prospect_id: uuid.UUID):
    prospect = await session.get(ProspectRecord, prospect_id)
    if prospect is None:
        raise NotFound("That prospect isn't there any more.")
    account = await session.get(AccountRecord, prospect.company_id) if prospect.company_id else None
    row = await settings.load(session)
    rep = await settings.rep_of(session, user_id)
    found = settings.credentials(row)
    return prospect, account, row, rep, found


async def route_for(session: AsyncSession, user_id: uuid.UUID, prospect_id: uuid.UUID, phone: str, chosen: str | None = None) -> tuple[route.Route, bool]:
    prospect, account, row, rep, found = await _context(session, user_id, prospect_id)
    country = route.country_of(phone, location_of(prospect), account.headquarters if account else None)
    picked = route.pick(
        country=country, rules=row.rules or [], default_tool=row.default_tool, tools_on=row.tools_on or {}, override_allowed=row.override_allowed,
        preferences=(rep.preferences if rep else None) or {}, aircall_ready=await aircall.why_not(found, rep), chosen=chosen,
    )  # fmt: skip
    return picked, row.override_allowed


def view(picked: route.Route, can_choose: bool) -> CallRoute:
    return CallRoute(tool=picked.tool, label=picked.label, country=picked.country, why=picked.why, fallback=picked.fallback, can_choose=can_choose)  # type: ignore[arg-type]


async def dial(session: AsyncSession, user_id: uuid.UUID, prospect_id: uuid.UUID, phone: str, chosen: str | None, now: datetime, *, via: str = "app") -> DialOut:
    """Phone: the page dials as today. Aircall: the phone docked in the CRM dials (via dock), or Aircall rings the rep's app;
    anything in the way sends it by Phone, with why. Either way the dial row is what Aircall's reports join."""
    picked, _ = await route_for(session, user_id, prospect_id, phone, chosen)
    if picked.tool is None:
        return DialOut(tool=PHONE, started=False, message=picked.why, dial_id=None)
    if picked.tool == PHONE:
        return DialOut(tool=PHONE, started=False, message=picked.fallback, dial_id=None)
    _, _, row, rep, found = await _context(session, user_id, prospect_id)
    assert rep is not None and found is not None  # route.pick only gives Aircall when both are there
    if via == "dock":
        dial_id = await records.start(session, user_id=user_id, contact_id=prospect_id, phone=phone, aircall_user_id=rep.aircall_user_id, now=now)
        await session.commit()
        return DialOut(tool=AIRCALL, started=True, message="Calling from the Aircall phone in the CRM.", dial_id=dial_id)
    problem = await aircall.dial(found, rep, phone)
    if problem:
        return DialOut(tool=PHONE, started=False, message=f"{problem}, so this call goes by Phone.", dial_id=None)
    dial_id = await records.start(session, user_id=user_id, contact_id=prospect_id, phone=phone, aircall_user_id=rep.aircall_user_id, now=now)
    await session.commit()
    return DialOut(tool=AIRCALL, started=True, message="Aircall is ringing your Aircall app. Answer it there and it dials them.", dial_id=dial_id)
