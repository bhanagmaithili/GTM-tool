"""The webinar results tile (E50-2): registered, attended, rate, meetings from attendees, cost per attendee; "No source yet" before the Zoom sync; nothing for other event types."""

from __future__ import annotations

import uuid
from datetime import date

from gtm.modules.events import webinar_results
from gtm.modules.events.during_models import EventLeadDetailRecord
from gtm.modules.events.models import EventRecord
from gtm.modules.events.spend_schemas import SpendAmount
from gtm.modules.intake.models import InboundLeadRecord as Lead
from gtm.modules.tool_sync.models import ToolConnection
from tests.gtm.factories import make_account


async def _event(session, type_="webinar") -> EventRecord:
    event = EventRecord(id=uuid.uuid4(), name=f"Onboarding live {uuid.uuid4().hex[:6]}", type=type_, date_start=date(2026, 11, 10), date_end=date(2026, 11, 10), workspace="marketing")
    session.add(event)
    await session.commit()
    return event


async def _person(session, event, email, attended, account=None, source="zoom") -> None:
    lead = Lead(source="import", email=email, first_name="P", status="pending", raw={}, account_id=account)
    session.add(lead)
    await session.flush()
    session.add(EventLeadDetailRecord(lead_id=lead.id, event_id=event.id, rating="warm" if attended else "cold", source=source, attended=attended or None, wave=1, workspace="marketing"))
    await session.flush()


async def test_no_figures_for_other_types_and_no_source_before_the_sync(db_session):
    assert await webinar_results.figures(db_session, await _event(db_session, "conference"), [], []) is None
    out = await webinar_results.figures(db_session, await _event(db_session), [], [])
    assert out is not None and not out.has_source and out.note == "No source yet" and out.registered == 0 and out.attendance_rate_pct is None


async def test_the_figures_count_zoom_people_only_and_never_convert_money(db_session):
    event = await _event(db_session)
    acme, other = await make_account(db_session, name="Acme", domain="acme.example"), await make_account(db_session, name="Other", domain="other.example")
    await _person(db_session, event, "a@acme.example", True, acme)
    await _person(db_session, event, "b@acme.example", False, acme)
    await _person(db_session, event, "c@other.example", True, other)
    await _person(db_session, event, "d@x.example", True, None)
    await _person(db_session, event, "phone@x.example", True, acme, source="phone")  # not a Zoom person: not counted
    db_session.add(ToolConnection(tool="zoom", enabled=True))
    await db_session.commit()
    meetings = [(uuid.uuid4(), acme), (uuid.uuid4(), acme), (uuid.uuid4(), uuid.uuid4())]  # two with an attendee's account, one with a stranger's
    out = await webinar_results.figures(db_session, event, [SpendAmount(currency="USD", amount_cents=30_000), SpendAmount(currency="GBP", amount_cents=9_000)], meetings)
    assert (out.registered, out.attended, out.attendance_rate_pct, out.meetings_from_attendees) == (4, 3, 75, 2)
    assert {(c.currency, c.amount_cents) for c in out.cost_per_attendee} == {("USD", 10_000), ("GBP", 3_000)}


async def test_nobody_attended_means_no_cost_per_attendee(db_session):
    event = await _event(db_session)
    await _person(db_session, event, "a@acme.example", False)
    out = await webinar_results.figures(db_session, event, [SpendAmount(currency="USD", amount_cents=5_000)], [])
    assert out.has_source and out.attended == 0 and out.attendance_rate_pct == 0 and out.cost_per_attendee == []
