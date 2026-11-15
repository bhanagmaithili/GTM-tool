"""Event logistics: travellers, the booth checklist, the goodies inventory and its shortfall alert, shipments, promotion and on-site tests."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, text

from gtm.modules.alerts import catalog
from gtm.modules.alerts.evaluate import run_checks
from gtm.modules.events import logistics_goodies as goodies
from gtm.modules.events import logistics_templates as tpl
from gtm.modules.events.logistics_models import GoodiesInventoryRecord
from gtm.modules.events.logistics_schemas import AllocationCreate, InventoryCreate
from gtm.modules.events.models import EventRecord
from gtm.modules.sourcing import runs
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for

NOW = datetime(2026, 11, 15, 12, 0)
TODAY = NOW.date()


async def an_event(session, name: str = "Test Summit", days: int = 20, **fields) -> EventRecord:
    row = EventRecord(id=uuid.uuid4(), name=name, date_start=TODAY + timedelta(days=days), date_end=TODAY + timedelta(days=days + 2), **fields)
    session.add(row)
    await session.flush()
    return row


async def actors(session):
    admin, marketing, ae = await make_user(session, role="admin"), await make_user(session, role="marketing"), await make_user(session, role="ae")
    await session.commit()
    return {"admin": admin, "marketing": marketing, "ae": ae}, {role: bearer(token_for(user, role=role)) for role, user in {"admin": admin, "marketing": marketing, "ae": ae}.items()}


def url(event, tail: str = "") -> str:
    return f"/api/v2/events/{event.id}/logistics{tail}"


async def test_travel_defaults_follow_international_and_the_transport_rule_is_only_a_suggestion(api, db_session):
    users, head = await actors(db_session)
    event = await an_event(db_session)
    await db_session.commit()
    home = await api.post(url(event, "/travellers"), json={"user_id": str(users["ae"]), "region": "california"}, headers=head["marketing"])
    assert home.status_code == 201, home.text
    items = {i["key"]: i for i in home.json()["travellers"][0]["items"]}
    assert [items[k]["status"] for k in ("visa", "forex")] == ["not_needed", "not_needed"]
    assert items["flights"]["status"] == "pending" and items["transport"]["suggestion"] == "car" and items["transport"]["status"] == "pending"
    abroad = await api.post(url(event, "/travellers"), json={"user_id": str(users["marketing"]), "international": True, "region": "london"}, headers=head["marketing"])
    items = {i["key"]: i for i in next(t for t in abroad.json()["travellers"] if t["user"]["id"] == str(users["marketing"]))["items"]}
    assert (items["visa"]["status"], items["forex"]["status"], items["transport"]["suggestion"]) == ("pending", "pending", "public transport")
    assert (await api.post(url(event, "/travellers"), json={"user_id": str(users["ae"])}, headers=head["marketing"])).status_code == 409
    traveller = home.json()["travellers"][0]["id"]
    done = await api.patch(url(event, f"/travellers/{traveller}"), json={"items": {"flights": {"status": "done", "note": "Window seat", "amount": "412.50", "currency": "usd", "vat_included": False}}}, headers=head["marketing"])
    flight = next(i for i in done.json()["travellers"][0]["items"] if i["key"] == "flights")
    assert (flight["status"], flight["note"], flight["amount"], flight["currency"], flight["vat_included"]) == ("done", "Window seat", "412.50", "USD", False)
    assert done.json()["summary"]["travel_items_done"] == 1
    assert (await api.patch(url(event, f"/travellers/{traveller}"), json={"items": {"coffee": {"status": "done"}}}, headers=head["marketing"])).status_code == 422


async def test_everyone_reads_and_only_logistics_people_change(api, db_session):
    users, head = await actors(db_session)
    event = await an_event(db_session)
    await db_session.commit()
    read = await api.get(url(event), headers=head["ae"])
    assert read.status_code == 200 and read.json()["can_edit"] is False
    assert (await api.get(url(event), headers=head["marketing"])).json()["can_edit"] is True
    for call in (api.post(url(event, "/booth/generate"), headers=head["ae"]), api.post(url(event, "/shipments"), json={}, headers=head["ae"]), api.post("/api/v2/event-goodies", json={"item": "Pen", "location": "sf_office"}, headers=head["ae"])):
        assert (await call).status_code == 403
    assert (await api.get(url(await_event(uuid.uuid4())), headers=head["ae"])).status_code == 404


def await_event(event_id):
    class Fake:
        id = event_id

    return Fake()


async def test_the_booth_checklist_comes_from_the_template_and_never_hides_what_the_package_covers(api, db_session):
    _, head = await actors(db_session)
    event = await an_event(db_session)
    await db_session.commit()
    first = await api.post(url(event, "/booth/generate"), headers=head["marketing"])
    booth = first.json()["booth"]
    assert len(booth) == len(tpl.BOOTH_TEMPLATE) and {b["group"] for b in booth} == set(tpl.GROUPS)
    assert len((await api.post(url(event, "/booth/generate"), headers=head["marketing"])).json()["booth"]) == len(booth)  # pressing it again adds nothing
    backdrop = next(b for b in booth if b["key"] == "backdrop_frame")
    changed = await api.patch(url(event, f"/booth/{backdrop['id']}"), json={"status": "covered_by_package", "amount": "1128.00", "currency": "GBP", "vat_included": True, "supplier": "Package vendor"}, headers=head["marketing"])
    assert changed.status_code == 200, changed.text
    after = changed.json()
    kept = next(b for b in after["booth"] if b["id"] == backdrop["id"])
    assert (kept["status"], kept["amount"], kept["currency"], kept["vat_included"]) == ("covered_by_package", "1128.00", "GBP", True)
    assert len(after["booth"]) == len(booth) and after["summary"]["booth_covered"] == 1 and after["summary"]["booth_decided"] == 1
    assert (await api.patch(url(event, f"/booth/{backdrop['id']}"), json={"status": "maybe"}, headers=head["marketing"])).status_code == 422
    assert (await api.patch(url(event, f"/booth/{backdrop['id']}"), json={"currency": "pounds"}, headers=head["marketing"])).status_code == 422
    extra = await api.post(url(event, "/booth"), json={"group": "Small items", "name": "Gift kits", "qty": 5, "status": "to_buy", "amount": "15000", "currency": "INR"}, headers=head["marketing"])
    assert extra.status_code == 201 and any(b["name"] == "Gift kits" and b["currency"] == "INR" for b in extra.json()["booth"])


async def test_inventory_is_standing_and_allocations_name_the_guest(api, db_session):
    _, head = await actors(db_session)
    event, later = await an_event(db_session, "Soon", 20), await an_event(db_session, "Later", 100)
    await db_session.commit()
    made = await api.post("/api/v2/event-goodies", json={"item": "Premium notebook", "kind": "premium", "quantity": 3, "location": "india_office", "condition": "new", "reusable": False, "amount": "20", "currency": "usd"}, headers=head["marketing"])
    assert made.status_code == 201, made.text
    item = made.json()[0]
    assert (item["location"], item["quantity"], item["currency"]) == ("india_office", 3, "USD")
    for target, qty, guest in ((event, 2, "Dana Reed"), (later, 2, None)):
        response = await api.post(url(target, "/goodies"), json={"item_id": item["id"], "qty": qty, "assigned_guest": guest}, headers=head["marketing"])
        assert response.status_code == 201, response.text
    view = (await api.get(url(event), headers=head["ae"])).json()
    gift = view["goodies"][0]
    assert (gift["assigned_guest"], gift["on_hand"], gift["shortfall"], gift["given_at"]) == ("Dana Reed", 3, 1, None) and view["summary"]["goodies_short"] == 1
    given = await api.patch(url(event, f"/goodies/{gift['id']}"), json={"given": True}, headers=head["marketing"])
    assert given.json()["goodies"][0]["given_at"] is not None
    stock = (await api.patch(f"/api/v2/event-goodies/{item['id']}", json={"quantity": 10}, headers=head["marketing"])).json()
    assert stock[0]["quantity"] == 10 and stock[0]["allocated_to_upcoming"] == 4
    assert (await api.get(url(event), headers=head["ae"])).json()["summary"]["goodies_short"] == 0


async def test_the_shortfall_alert_is_configurable_and_says_each_thing_once(db_session):
    owner = await make_user(db_session, role="marketing")
    event, far = await an_event(db_session, "Close", 20, created_by_id=owner), await an_event(db_session, "Far", 90, created_by_id=owner)
    stock = await goodies.add_item(db_session, InventoryCreate(item="Kit bag", location="sf_office", quantity=5), NOW)
    for target in (event, far):
        await goodies.allocate(db_session, target.id, AllocationCreate(item_id=stock.id, qty=4), NOW)
    rule = catalog.BY_KEY["goodies_shortfall"]
    assert rule.defaults()["weeks_before"] == 4 and rule.starts_on is False
    now = datetime(2026, 11, 15, 12, tzinfo=timezone.utc)
    alerts = await run_checks(db_session, [(rule, {**rule.defaults()})], now)
    assert [(a.user_id, a.dedup_key) for a in alerts] == [(owner, f"alert:goodies_shortfall:{event.id}:{stock.id}")]  # the far event is outside four weeks
    assert "Kit bag" in alerts[0].title and "8" in alerts[0].body
    wider = await run_checks(db_session, [(rule, {**rule.defaults(), "weeks_before": 14})], now)
    assert len(wider) == 2
    stock.quantity = 8
    await db_session.flush()
    assert await run_checks(db_session, [(rule, {**rule.defaults()})], now) == []


async def test_shipments_promotion_and_onsite_checks(api, db_session):
    users, head = await actors(db_session)
    event = await an_event(db_session)
    await db_session.commit()
    ship = await api.post(url(event, "/shipments"), json={"from_place": "SF office", "to_place": "Venue", "carrier": "DHL", "tracking": "TRK123", "eta": "2026-12-01", "items": "Backdrop, 2 boxes", "return_label": True, "amount": "90", "currency": "GBP", "vat_included": False}, headers=head["marketing"])
    assert ship.status_code == 201, ship.text
    row = ship.json()["shipments"][0]
    assert (row["carrier"], row["return_label"], row["currency"], row["status"]) == ("DHL", True, "GBP", "planned") and ship.json()["summary"]["shipments_open"] == 1
    delivered = await api.patch(url(event, f"/shipments/{row['id']}"), json={"status": "delivered", "tracking": None}, headers=head["marketing"])
    assert delivered.json()["shipments"][0]["tracking"] is None and delivered.json()["summary"]["shipments_open"] == 0
    promo = await api.post(url(event, "/promotions"), json={"type": "email", "title": "What to expect", "owner_id": str(users["marketing"]), "due_at": "2026-11-28T09:00:00Z"}, headers=head["marketing"])
    assert promo.status_code == 201, promo.text
    one = promo.json()["promotions"][0]
    assert one["owner"]["id"] == str(users["marketing"]) and one["status"] == "planned"
    done = await api.patch(url(event, f"/promotions/{one['id']}"), json={"status": "done", "link": "https://example.com/post"}, headers=head["marketing"])
    assert done.json()["summary"]["promotion_done"] == 1
    assert (await api.post(url(event, "/promotions"), json={"type": "carrier-pigeon"}, headers=head["marketing"])).status_code == 422
    checks = (await api.post(url(event, "/onsite/generate"), headers=head["marketing"])).json()["onsite"]
    assert [c["key"] for c in checks] == [k for k, _ in tpl.ONSITE_TEMPLATE]
    assert len((await api.post(url(event, "/onsite/generate"), headers=head["marketing"])).json()["onsite"]) == len(checks)
    ticked = await api.patch(url(event, f"/onsite/{checks[0]['id']}"), json={"status": "done", "note": "Scanned from two phones"}, headers=head["marketing"])
    first = ticked.json()["onsite"][0]
    assert first["status"] == "done" and first["tested_by"]["id"] == str(users["marketing"]) and first["tested_at"]
    assert (await api.delete(url(event, f"/onsite/{checks[0]['id']}"), headers=head["marketing"])).status_code == 204


async def test_partner_rows_stay_out_of_the_sales_view(api, db_session):
    _, head = await actors(db_session)
    event = await an_event(db_session)
    await db_session.execute(text("INSERT INTO event_shipments (id, event_id, workspace, carrier) VALUES (:id, :event, 'partner', 'Hidden')"), {"id": uuid.uuid4(), "event": event.id})
    await db_session.execute(text("INSERT INTO goodies_inventory (id, workspace, item, location) VALUES (:id, 'partner', 'Hidden pen', 'sf_office')"), {"id": uuid.uuid4()})
    await db_session.commit()
    assert (await api.get(url(event), headers=head["ae"])).json()["shipments"] == []
    assert await api.get("/api/v2/event-goodies", headers=head["ae"]) is not None
    assert [i["item"] for i in (await api.get("/api/v2/event-goodies", headers=head["ae"])).json()] == []


class Studio:
    """The runs tick only needs a Studio to call; the quantities agent's start is covered by the payload and finish below."""


async def test_the_goodies_agent_ships_off_and_only_suggests(api, db_session):
    users, head = await actors(db_session)
    event = await an_event(db_session, location="Anywhere")
    await goodies.add_item(db_session, InventoryCreate(item="Brochure", kind="brochure", location="sf_office", quantity=100), NOW)
    await db_session.commit()
    slot = await db_session.get(StudioJobSlotRecord, goodies.SLOT)
    assert slot is not None and slot.kind == "agent" and slot.enabled is False and slot.studio_id is None
    assert (await api.post(url(event, "/goodies/suggest"), headers=head["marketing"])).status_code == 409
    assert (await api.get(url(event, "/goodies/suggestion"), headers=head["ae"])).json()["status"] == "none"
    slot.enabled, slot.studio_id = True, "agent-1"
    await db_session.commit()
    asked = await api.post(url(event, "/goodies/suggest"), headers=head["marketing"])
    assert asked.status_code == 202, asked.text
    assert (await api.post(url(event, "/goodies/suggest"), headers=head["marketing"])).status_code == 409
    run = await db_session.get(StudioRunRecord, uuid.UUID(asked.json()["run_id"]))
    import json

    payload = await runs._payload_for(db_session, run, NOW)
    data = json.loads(payload["data"])
    assert set(data) >= {"event", "expected", "inventory", "past_events_usage"} and data["inventory"][0]["item"] == "Brochure" and data["event"]["city"] == "Anywhere"
    await runs.finish(db_session, run, status="succeeded", output={"items": [{"item_id": data["inventory"][0]["item_id"], "qty_needed": 150, "shortfall": 50, "reason": "Past events"}], "premium_gifts": [{"guest": "Dana", "item": "Notebook"}]}, error=None, now=NOW)
    await db_session.commit()
    seen = (await api.get(url(event, "/goodies/suggestion"), headers=head["ae"])).json()
    assert seen["items"][0]["shortfall"] == 50 and seen["premium_gifts"][0]["guest"] == "Dana"
    assert (await api.get(url(event), headers=head["ae"])).json()["goodies"] == []  # nothing is allocated from a suggestion


async def test_the_whats_new_row_and_the_new_tables_are_in_place(db_session):
    row = (await db_session.execute(text("SELECT notes_by_persona, simulation_personas FROM release WHERE version = 'v5.30-evlogist'"))).one()
    assert set(row[0]) == {"ae", "sdr", "admin", "annie"} and set(row[1]) == {"rep-event-logistics", "admin-event-logistics"}
    for table in ("event_travellers", "event_booth_items", "goodies_inventory", "event_goodies_alloc", "event_shipments", "event_promotions", "event_onsite_checks"):
        found = (await db_session.execute(text("SELECT column_name FROM information_schema.columns WHERE table_name = :t"), {"t": table})).scalars().all()
        assert ("workspace" in found) is True, table
    assert workspace.SALES == "sales"
    assert (await db_session.scalar(select(GoodiesInventoryRecord.id).limit(1))) is None  # no seeded stock
