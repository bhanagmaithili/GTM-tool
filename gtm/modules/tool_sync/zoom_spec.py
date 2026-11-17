"""Zoom webinars (E50-1): every day, last 30 days' webinar, registrant and attendee numbers into the metric store, and the people as event leads. Read only toward Zoom.

Each Zoom webinar is matched to a CRM event of type webinar by name and day (the CRM never creates an event for one: unmatched webinars are counted and say so). Each registrant
becomes an event lead of that event (an inbound lead, channel ``events:<name>``, waiting in the inbox like any lead), rated cold, or warm once they attended. The same person is never
added twice to one event, whether they come from the registrants or the attendees; an existing lead is only marked as attended. Nothing is ever sent to anyone.
"""

from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.brevo import ToolError
from gtm.integrations.zoom import Zoom, day_of
from gtm.modules.events.during_models import EventLeadDetailRecord
from gtm.modules.events.models import EventRecord
from gtm.modules.intake import activity, service
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.intake.schemas import LeadIn
from gtm.modules.tool_sync.spec import Field, Site, ToolSpec

logger = logging.getLogger(__name__)
KEYS = ("zoom_webinars_30d", "zoom_registrants_30d", "zoom_attendees_30d")
SOURCE = "zoom"
AGENT = "Zoom sync"
WINDOW_DAYS = 30


def _client(values: dict[str, str]) -> Zoom:
    return Zoom(values["account_id"], values["client_id"], values["client_secret"])


async def _test(client: Zoom) -> str:
    return f"working: {await client.whoami()}"


def _past(webinar: dict[str, Any], today: date) -> bool:
    day = day_of(webinar.get("start_time"))
    return day is not None and day <= today


async def _fetch(client: Zoom, day: date) -> list[Site]:
    """The 30 days ending on ``day``: webinars held, people registered for them, people who attended."""
    held = [w for w in await client.webinars(day - timedelta(days=WINDOW_DAYS), day) if _past(w, day)]
    registrants = attendees = 0
    for webinar in held:
        registrants += len(await client.registrants(str(webinar["id"])))
        attendees += len({_email(p) or str(p.get("name")) for p in await client.attendees(str(webinar["id"]))})
    return [Site("zoom_webinars_30d", float(len(held)), "count"), Site("zoom_registrants_30d", float(registrants), "count"), Site("zoom_attendees_30d", float(attendees), "count")]


def _email(person: dict[str, Any]) -> str:
    return str(person.get("email") or person.get("user_email") or "").strip().lower()


async def _event_for(session: AsyncSession, webinar: dict[str, Any]) -> EventRecord | None:
    """The CRM webinar event with this topic on this day (a day either side, for time zones). Exactly one, or none."""
    topic, day = " ".join(str(webinar.get("topic") or "").split()).lower(), day_of(webinar.get("start_time"))
    if not topic or day is None:
        return None
    rows = (
        await session.scalars(
            select(EventRecord).where(
                EventRecord.type == "webinar",
                func.lower(EventRecord.name) == topic,
                EventRecord.date_start.between(day - timedelta(days=1), day + timedelta(days=1)),
            ).limit(2)
        )
    ).all()
    return rows[0] if len(rows) == 1 else None


async def _import(session: AsyncSession, event: EventRecord, person: dict[str, Any], attended: bool, day: date | None) -> str:
    """One person as an event lead: "new", "existing" (already this event's lead: only marked attended) or "no_email"."""
    email = _email(person)
    if not email:
        return "no_email"
    details = await session.scalar(
        select(EventLeadDetailRecord).join(Lead, Lead.id == EventLeadDetailRecord.lead_id).where(EventLeadDetailRecord.event_id == event.id, func.lower(Lead.email) == email).limit(1)
    )
    if details is not None:
        if attended and details.attended is not True:
            details.attended = True
            if details.source == SOURCE and details.rating == "cold":
                details.rating = "warm"
            await activity.record(session, details.lead_id, "event_attended", f"Attended {event.name} (Zoom).", agent=AGENT, detail={"event_id": str(event.id)})
        return "existing"
    name = " ".join(str(person.get("name") or "").split()) or " ".join(f"{person.get('first_name') or ''} {person.get('last_name') or ''}".split())
    lead_in = LeadIn(
        email=email, name=name or None, company=person.get("org") or person.get("company") or None, title=person.get("job_title") or None, phone=person.get("phone") or None,
    )
    channel = f"events:{' '.join(event.name.split())}"
    result = await service.receive(session, [lead_in], form=event.name, channel=channel, imported_by=None, commit=False)
    lead = await session.get(Lead, result.ids[0]) if result.ids else None
    if lead is None:  # the same person is already waiting in the inbox from elsewhere: the webinar is recorded on that lead
        lead = await session.scalar(select(Lead).where(func.lower(Lead.email) == email).order_by(Lead.received_at.desc()).limit(1))
    if lead is None:
        raise ToolError(f"{email} could not be saved as a lead: {result.errors[0].message if result.errors else 'no reason given'}.")
    if await session.get(EventLeadDetailRecord, lead.id) is not None:  # already another event's lead: one sidecar per lead, so nothing more is written
        return "existing"
    session.add(
        EventLeadDetailRecord(
            lead_id=lead.id, event_id=event.id, rating="warm" if attended else "cold", captured_by_id=None, source=SOURCE, attended=attended or None, day=day, wave=1,
            workspace=getattr(event, "workspace", None) or "marketing", note="Zoom webinar " + ("attendee" if attended else "registrant"),
        )
    )
    await session.flush()
    await activity.record(session, lead.id, "event_captured", f"{'Attended' if attended else 'Registered for'} {event.name} (Zoom).", agent=AGENT, detail={"event_id": str(event.id), "source": SOURCE})
    return "new"


async def _pull(session: AsyncSession, client: Zoom, day: date) -> dict[str, int]:
    """Registrants and attendees of the webinars from 30 days back to 30 ahead, as event leads of the matching CRM events. A person who fails is counted, never silently dropped."""
    counts = {"leads_new": 0, "leads_existing": 0, "leads_no_email": 0, "leads_failed": 0, "webinars_unmatched": 0}
    for webinar in await client.webinars(day - timedelta(days=WINDOW_DAYS), day + timedelta(days=WINDOW_DAYS)):
        event = await _event_for(session, webinar)
        if event is None:
            counts["webinars_unmatched"] += 1
            continue
        webinar_id, when = str(webinar["id"]), day_of(webinar.get("start_time"))
        people: dict[str, tuple[dict[str, Any], bool]] = {}
        for p in await client.registrants(webinar_id):
            people[_email(p) or f"none:{id(p)}"] = (p, False)
        for p in await client.attendees(webinar_id):
            key = _email(p) or f"none:{id(p)}"
            people[key] = ({**people.get(key, ({}, False))[0], **{k: v for k, v in p.items() if v}}, True)
        for person, attended in people.values():
            try:
                async with session.begin_nested():
                    counts[f"leads_{await _import(session, event, person, attended, when)}"] += 1
            except Exception:  # noqa: BLE001 - counted and logged, the rest of the webinar still comes in
                logger.exception("Zoom person could not be imported")
                counts["leads_failed"] += 1
    return counts


SPEC = ToolSpec(
    tool="zoom",
    label="Zoom (webinars)",
    about="Every day reads the last 30 days of webinars (read only) into the numbers behind the webinar tiles, and brings registrants and attendees in as event leads of the matching webinar event (same name and day; nothing is created for a webinar with no event, it is counted). No one is ever emailed. Needs a Server-to-Server OAuth app with webinar:read:admin and report:read:admin.",
    fields=(Field("account_id", "Zoom account id"), Field("client_id", "Client id"), Field("client_secret", "Client secret", secret=True)),
    cadence="daily",
    make_client=_client,
    test=_test,
    fetch=_fetch,
    pull=_pull,
    catch_up=False,  # a 30-day snapshot as of the day it is read, like Brevo; people are pulled idempotently each day
    csv_fallback="Upload the registrant and attendee reports from Zoom on the event's Leads tab, or type the counts in Control panel > Edit tiles and numbers.",
    keys=KEYS,
)
