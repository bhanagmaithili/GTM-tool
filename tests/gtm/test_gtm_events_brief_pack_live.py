"""The brief pack agent is told the logistics as they are when its run starts, for a Sales event and a Partnership event alike."""
from __future__ import annotations

import json
import uuid
from datetime import date, datetime, timedelta

from gtm.modules.events import during_agents as agents
from gtm.modules.events.logistics_models import EventBoothItemRecord, EventShipmentRecord, EventTravellerRecord
from gtm.modules.events.models import EventRecord
from gtm.modules.sourcing.models import StudioRunRecord
from tests.gtm.factories import bearer, make_user, token_for

NOW = datetime(2026, 11, 15, 12, 0)
V1 = "/api/v2/events"


async def sent_to_agent(session, event, traveller=None) -> dict:
    run = StudioRunRecord(id=uuid.uuid4(), job_slot=agents.BRIEF_PACK, status="queued", is_test=False, queued_at=NOW, counts={}, skipped=[], request={"event_id": str(event.id), "traveller_id": str(traveller) if traveller else None})
    session.add(run)
    await session.flush()
    return json.loads((await agents.build(session, run, NOW))["data"])


async def test_a_change_in_the_logistics_tab_shows_in_the_next_brief_pack(api, db_session):
    marketing, ae = await make_user(db_session, role="marketing"), await make_user(db_session, role="ae", name="Bhavya")
    event = EventRecord(id=uuid.uuid4(), name="Test Summit", date_start=date(2026, 12, 2), date_end=date(2026, 12, 4))
    db_session.add(event)
    await db_session.commit()
    head = bearer(token_for(marketing, role="marketing"))
    made = await api.post(f"{V1}/{event.id}/logistics/travellers", json={"user_id": str(ae), "region": "london"}, headers=head)
    assert made.status_code == 201, made.text
    first = await sent_to_agent(db_session, event, ae)
    flights = next(i for i in first["logistics"]["travel"][0]["items"] if i["item"] == "Flights booked")
    assert flights["status"] == "pending" and flights["note"] is None
    await api.patch(f"{V1}/{event.id}/logistics/travellers/{made.json()['travellers'][0]['id']}", json={"items": {"flights": {"status": "done", "note": "BA 117, window", "amount": "412.50", "currency": "gbp"}}}, headers=head)
    await api.post(f"{V1}/{event.id}/logistics/booth", json={"group": "Structure", "name": "Banner stand", "qty": 2, "status": "to_ship"}, headers=head)
    await api.post(f"{V1}/{event.id}/logistics/shipments", json={"from_place": "SF office", "to_place": "ExCeL London", "carrier": "DHL"}, headers=head)
    second = await sent_to_agent(db_session, event, ae)
    flights = next(i for i in second["logistics"]["travel"][0]["items"] if i["item"] == "Flights booked")
    assert (flights["status"], flights["note"], flights["amount"], flights["currency"]) == ("done", "BA 117, window", "412.50", "GBP")
    assert [(b["item"], b["qty"], b["status"]) for b in second["booth"]["items"]] == [("Banner stand", 2, "to_ship")]
    assert [(s["to"], s["carrier"]) for s in second["logistics"]["shipments"]] == [("ExCeL London", "DHL")]
    # Naming a traveller keeps only that person's trip; everyone going keeps every trip.
    other = await make_user(db_session, role="ae", name="Cy")
    await api.post(f"{V1}/{event.id}/logistics/travellers", json={"user_id": str(other)}, headers=head)
    assert [t["traveller"] for t in (await sent_to_agent(db_session, event, ae))["logistics"]["travel"]] == ["Bhavya"]
    assert len((await sent_to_agent(db_session, event))["logistics"]["travel"]) == 2


async def test_a_partnership_events_logistics_reach_the_brief_pack_too(db_session):
    user = await make_user(db_session, role="ae", name="Dee")
    event = EventRecord(id=uuid.uuid4(), name="Partner Summit", date_start=date.today(), date_end=date.today() + timedelta(days=1), workspace="partner")
    db_session.add(event)
    await db_session.flush()
    ws = {"workspace": "partner"}
    db_session.add_all([
        EventTravellerRecord(id=uuid.uuid4(), event_id=event.id, user_id=user, items={"flights": {"status": "done", "note": "Booked"}}, **ws),
        EventBoothItemRecord(id=uuid.uuid4(), event_id=event.id, group="Structure", name="Pop-up wall", qty=1, **ws),
        EventShipmentRecord(id=uuid.uuid4(), event_id=event.id, to_place="Berlin", **ws),
    ])
    await db_session.commit()
    sent = await sent_to_agent(db_session, event, user)
    assert sent["logistics"]["travel"][0]["traveller"] == "Dee" and sent["booth"]["items"][0]["item"] == "Pop-up wall" and sent["logistics"]["shipments"][0]["to"] == "Berlin"
