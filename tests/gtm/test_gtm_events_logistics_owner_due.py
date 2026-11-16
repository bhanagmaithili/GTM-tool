"""Event deliverables T3: owner and due date on booth items, shipments and travellers; tasks only while the switch is on. Sends nothing."""
from __future__ import annotations

from sqlalchemy import select, text

from gtm.modules.events import checklist, config
from gtm.modules.events import logistics_tasks as lt
from gtm.modules.outreach.system_tasks import tasks as task_table
from tests.gtm.factories import make_user
from tests.gtm.test_gtm_events_logistics import NOW, actors, an_event, url


async def switch(session, who, on=True):
    await config.save(session, who, approval_chain=None, tasks_enabled=on, now=NOW)
    await session.commit()


async def tasks_of(session, kind, row_id):
    return (await session.execute(select(task_table.c.status, task_table.c.title, task_table.c.due_at, task_table.c.assigned_to_id, task_table.c.workspace, task_table.c.entity_type).where(task_table.c.system_key.in_((lt.task_key(kind, row_id), lt.task_key(kind, row_id) + checklist.CLOSED_BY_ITEM))))).all()


async def test_booth_items_and_shipments_accept_and_read_an_owner_and_a_due_date(api, db_session):
    users, head = await actors(db_session)
    event = await an_event(db_session)
    await db_session.commit()
    made = await api.post(url(event, "/booth"), json={"group": "Structure", "name": "Banner", "owner_id": str(users["ae"]), "due_date": "2026-11-25"}, headers=head["marketing"])
    assert made.status_code == 201, made.text
    item = made.json()["booth"][0]
    assert item["owner"]["id"] == str(users["ae"]) and item["due_date"] == "2026-11-25"
    cleared = await api.patch(url(event, f"/booth/{item['id']}"), json={"owner_id": None, "due_date": None}, headers=head["marketing"])
    assert (cleared.json()["booth"][0]["owner"], cleared.json()["booth"][0]["due_date"]) == (None, None)
    ship = await api.post(url(event, "/shipments"), json={"carrier": "DHL", "eta": "2026-11-30", "owner_id": str(users["marketing"]), "due_date": "2026-11-24"}, headers=head["marketing"])
    row = ship.json()["shipments"][0]
    assert (row["owner"]["id"], row["due_date"], row["eta"]) == (str(users["marketing"]), "2026-11-24", "2026-11-30")  # eta is kept as it was
    traveller = await api.post(url(event, "/travellers"), json={"user_id": str(users["ae"]), "due_date": "2026-11-20"}, headers=head["marketing"])
    assert traveller.json()["travellers"][0]["due_date"] == "2026-11-20"
    moved = await api.patch(url(event, f"/travellers/{traveller.json()['travellers'][0]['id']}"), json={"due_date": "2026-11-22"}, headers=head["marketing"])
    assert moved.json()["travellers"][0]["due_date"] == "2026-11-22"


async def test_an_owner_must_be_a_real_active_person(api, db_session):
    users, head = await actors(db_session)
    gone = await make_user(db_session, role="ae")
    await db_session.execute(text("UPDATE users SET is_active = false WHERE id = :id"), {"id": gone})
    event = await an_event(db_session)
    await db_session.commit()
    inactive = await api.post(url(event, "/booth"), json={"group": "Structure", "name": "Banner", "owner_id": str(gone)}, headers=head["marketing"])
    assert inactive.status_code == 422 and "isn't active" in inactive.text
    import uuid

    missing = await api.post(url(event, "/shipments"), json={"owner_id": str(uuid.uuid4())}, headers=head["marketing"])
    assert missing.status_code == 404
    item = (await api.post(url(event, "/booth"), json={"group": "Structure", "name": "Banner"}, headers=head["marketing"])).json()["booth"][0]
    assert (await api.patch(url(event, f"/booth/{item['id']}"), json={"owner_id": str(gone)}, headers=head["marketing"])).status_code == 422


async def test_no_task_while_the_switch_is_off(api, db_session):
    users, head = await actors(db_session)
    event = await an_event(db_session)
    await db_session.commit()
    made = await api.post(url(event, "/booth"), json={"group": "Structure", "name": "Banner", "owner_id": str(users["ae"]), "due_date": "2026-11-25"}, headers=head["marketing"])
    assert await tasks_of(db_session, "booth", made.json()["booth"][0]["id"]) == []
    assert (await db_session.execute(select(task_table.c.id).where(task_table.c.system_key.like("event_logistics:%")))).all() == []


async def test_a_booth_item_with_owner_and_due_makes_one_task_that_follows_edits_and_closes_when_done(api, db_session):
    users, head = await actors(db_session)
    event = await an_event(db_session, name="Test Summit")
    await switch(db_session, users["admin"])
    ownerless = (await api.post(url(event, "/booth"), json={"group": "Structure", "name": "No owner", "due_date": "2026-11-25"}, headers=head["marketing"])).json()["booth"][0]
    undated = (await api.post(url(event, "/booth"), json={"group": "Structure", "name": "No date", "owner_id": str(users["ae"])}, headers=head["marketing"])).json()["booth"][0]
    assert await tasks_of(db_session, "booth", ownerless["id"]) == [] and await tasks_of(db_session, "booth", undated["id"]) == []
    item = (await api.post(url(event, "/booth"), json={"group": "Structure", "name": "Banner", "owner_id": str(users["ae"]), "due_date": "2026-11-25"}, headers=head["marketing"])).json()["booth"]
    item = next(b for b in item if b["name"] == "Banner")
    rows = await tasks_of(db_session, "booth", item["id"])
    assert [(r.status, r.title, r.due_at.date().isoformat(), r.assigned_to_id, r.entity_type, r.workspace) for r in rows] == [("open", "Test Summit: Banner", "2026-11-25", users["ae"], "event", "sales")]
    again = await api.patch(url(event, f"/booth/{item['id']}"), json={"note": "x"}, headers=head["marketing"])  # an unrelated edit: still one task
    assert again.status_code == 200 and len(await tasks_of(db_session, "booth", item["id"])) == 1
    await api.patch(url(event, f"/booth/{item['id']}"), json={"due_date": "2026-11-28", "owner_id": str(users["marketing"])}, headers=head["marketing"])
    rows = await tasks_of(db_session, "booth", item["id"])
    assert [(r.due_at.date().isoformat(), r.assigned_to_id) for r in rows] == [("2026-11-28", users["marketing"])]  # moved, not duplicated
    await api.patch(url(event, f"/booth/{item['id']}"), json={"status": "to_buy"}, headers=head["marketing"])
    assert [r.status for r in await tasks_of(db_session, "booth", item["id"])] == ["open"]  # to buy is not done
    await api.patch(url(event, f"/booth/{item['id']}"), json={"status": "covered_by_package"}, headers=head["marketing"])
    assert [r.status for r in await tasks_of(db_session, "booth", item["id"])] == ["completed"]


async def test_completing_the_task_leaves_the_item_as_it_was(api, db_session):
    users, head = await actors(db_session)
    event = await an_event(db_session)
    await switch(db_session, users["admin"])
    item = (await api.post(url(event, "/booth"), json={"group": "Structure", "name": "Banner", "status": "to_buy", "owner_id": str(users["ae"]), "due_date": "2026-11-25"}, headers=head["marketing"])).json()["booth"][0]
    await db_session.execute(text("UPDATE tasks SET status = 'completed', completed_at = now() WHERE system_key = :k"), {"k": lt.task_key("booth", item["id"])})
    await db_session.commit()
    after = (await api.patch(url(event, f"/booth/{item['id']}"), json={"note": "still to buy"}, headers=head["marketing"])).json()["booth"][0]
    assert after["status"] == "to_buy"  # the item is the source of truth
    # A ticked task stays closed while the item's owner and due date are unchanged; a new due date raises one open task (never two).
    assert [r.status for r in await tasks_of(db_session, "booth", item["id"])] == ["completed"]
    await api.patch(url(event, f"/booth/{item['id']}"), json={"due_date": "2026-11-27"}, headers=head["marketing"])
    assert sorted(r.status for r in await tasks_of(db_session, "booth", item["id"])) == ["completed", "open"]


async def test_a_shipment_task_closes_when_delivered_and_a_removed_item_leaves_none(api, db_session):
    users, head = await actors(db_session)
    event = await an_event(db_session)
    await switch(db_session, users["admin"])
    ship = (await api.post(url(event, "/shipments"), json={"items": "Banner stands", "owner_id": str(users["ae"]), "due_date": "2026-11-24", "eta": "2026-11-30"}, headers=head["marketing"])).json()["shipments"][0]
    rows = await tasks_of(db_session, "shipment", ship["id"])
    assert [(r.status, r.title, r.due_at.date().isoformat()) for r in rows] == [("open", f"{event.name}: Shipment: Banner stands", "2026-11-24")]  # due is the send-by date, not the eta
    await api.patch(url(event, f"/shipments/{ship['id']}"), json={"status": "delivered"}, headers=head["marketing"])
    assert [r.status for r in await tasks_of(db_session, "shipment", ship["id"])] == ["completed"]
    other = (await api.post(url(event, "/shipments"), json={"carrier": "UPS", "owner_id": str(users["ae"]), "due_date": "2026-11-24"}, headers=head["marketing"])).json()["shipments"][-1]
    assert [r.status for r in await tasks_of(db_session, "shipment", other["id"])] == ["open"]
    assert (await api.delete(url(event, f"/shipments/{other['id']}"), headers=head["marketing"])).status_code == 204
    assert [r.status for r in await tasks_of(db_session, "shipment", other["id"])] == ["completed"]


async def test_a_traveller_task_is_for_the_traveller_and_closes_when_every_item_is_settled(api, db_session):
    users, head = await actors(db_session)
    event = await an_event(db_session)
    await switch(db_session, users["admin"])
    undated = (await api.post(url(event, "/travellers"), json={"user_id": str(users["marketing"])}, headers=head["marketing"])).json()["travellers"][0]
    assert await tasks_of(db_session, "traveller", undated["id"]) == []
    made = await api.post(url(event, "/travellers"), json={"user_id": str(users["ae"]), "due_date": "2026-11-20"}, headers=head["marketing"])
    trip = next(t for t in made.json()["travellers"] if t["user"]["id"] == str(users["ae"]))
    rows = await tasks_of(db_session, "traveller", trip["id"])
    assert [(r.status, r.assigned_to_id, r.due_at.date().isoformat()) for r in rows] == [("open", users["ae"], "2026-11-20")]
    assert rows[0].title.startswith(f"{event.name}: Travel for ")
    settled = {key: {"status": "done" if key != "visa" else "not_needed"} for key in ("flights", "hotel", "transport", "event_pass", "forex", "visa")}
    await api.patch(url(event, f"/travellers/{trip['id']}"), json={"items": settled}, headers=head["marketing"])
    assert [r.status for r in await tasks_of(db_session, "traveller", trip["id"])] == ["completed"]


async def test_the_task_takes_the_owners_workspace_and_the_checklist_sync_catches_older_items(api, db_session):
    users, head = await actors(db_session)
    await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": users["marketing"]})
    event = await an_event(db_session)
    item = (await api.post(url(event, "/booth"), json={"group": "Structure", "name": "Banner", "owner_id": str(users["marketing"]), "due_date": "2026-11-25"}, headers=head["marketing"])).json()["booth"][0]
    assert await tasks_of(db_session, "booth", item["id"]) == []  # made while the switch was off
    await switch(db_session, users["admin"])
    assert await checklist.sync_tasks(db_session, event, NOW) == 0  # switching on already swept the older item
    assert [r.workspace for r in await tasks_of(db_session, "booth", item["id"])] == ["marketing"]
    assert await checklist.sync_tasks(db_session, event, NOW) == 0  # idempotent
