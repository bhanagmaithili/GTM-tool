"""Logistics: Not Applicable for a whole section and for one value in a section's dropdown. It never counts as incomplete: summary, readiness, tasks, spend, alert, brief pack."""
from __future__ import annotations

from datetime import datetime, timezone


from gtm.modules.alerts import catalog
from gtm.modules.alerts.evaluate import run_checks
from gtm.modules.events import logistics_goodies as goodies
from gtm.modules.events import readiness
from gtm.modules.events.logistics_schemas import AllocationCreate, InventoryCreate
from tests.gtm.factories import make_user
from tests.gtm.test_gtm_events_brief_pack_live import sent_to_agent
from tests.gtm.test_gtm_events_logistics import NOW, TODAY, actors, an_event, url
from tests.gtm.test_gtm_events_logistics_owner_due import switch, tasks_of


async def na(api, event, section, head, on=True):
    return await api.put(url(event, f"/sections/{section}"), json={"not_applicable": on}, headers=head)


async def test_a_section_marked_not_applicable_leaves_every_count_and_comes_back_when_unmarked(api, db_session):
    users, head = await actors(db_session)
    event = await an_event(db_session, days=3)  # close enough for the on-site tests to count
    await db_session.commit()
    await api.post(url(event, "/travellers"), json={"user_id": str(users["ae"])}, headers=head["marketing"])
    await api.post(url(event, "/booth"), json={"group": "Structure", "name": "Banner"}, headers=head["marketing"])
    await api.post(url(event, "/shipments"), json={"carrier": "DHL", "eta": str(TODAY)}, headers=head["marketing"])
    await api.post(url(event, "/promotions"), json={"type": "post", "title": "Teaser"}, headers=head["marketing"])
    await api.post(url(event, "/onsite"), json={"name": "Badge scanner"}, headers=head["marketing"])
    before = (await api.get(url(event), headers=head["ae"])).json()
    assert before["not_applicable"] == [] and before["summary"]["travel_items_total"] > 0 and before["summary"]["booth_total"] == 1
    assert {g["key"] for g in await readiness.gaps_of(db_session, event, TODAY)} >= {"travel_open", "booth_undecided", "shipments_late", "promotion_open", "onsite_untested"}
    for section in ("travel", "booth", "shipments", "promotion", "onsite"):
        done = await na(api, event, section, head["marketing"])
        assert done.status_code == 200, done.text
    after = (await api.get(url(event), headers=head["ae"])).json()
    assert after["not_applicable"] == ["booth", "onsite", "promotion", "shipments", "travel"]
    s = after["summary"]
    assert (s["travel_items_total"], s["booth_total"], s["shipments_open"], s["promotion_total"], s["onsite_total"]) == (0, 0, 0, 0, 0)
    assert len(after["travellers"]) == 1 and len(after["booth"]) == 1  # the rows are kept
    await db_session.refresh(event)
    keys = {g["key"] for g in await readiness.gaps_of(db_session, event, TODAY)}
    assert keys.isdisjoint({"no_travellers", "travel_open", "booth_undecided", "shipments_late", "promotion_open", "onsite_untested"})
    back = await na(api, event, "booth", head["marketing"], on=False)
    assert back.json()["not_applicable"] == ["onsite", "promotion", "shipments", "travel"] and back.json()["summary"]["booth_total"] == 1
    assert (await na(api, event, "coffee", head["marketing"])).status_code == 422
    assert (await na(api, event, "booth", head["ae"])).status_code == 403


async def test_not_applicable_as_a_value_in_a_dropdown_counts_as_nothing_left(api, db_session):
    users, head = await actors(db_session)
    event = await an_event(db_session)
    await db_session.commit()
    booth = (await api.post(url(event, "/booth"), json={"group": "Structure", "name": "Banner", "amount": "50", "currency": "usd"}, headers=head["marketing"])).json()["booth"][0]
    ship = (await api.post(url(event, "/shipments"), json={"carrier": "DHL", "eta": str(TODAY), "amount": "30", "currency": "usd"}, headers=head["marketing"])).json()["shipments"][0]
    promo = (await api.post(url(event, "/promotions"), json={"type": "post", "title": "Teaser"}, headers=head["marketing"])).json()["promotions"][0]
    assert {g["key"] for g in await readiness.gaps_of(db_session, event, TODAY)} >= {"booth_undecided", "shipments_late", "promotion_open"}
    for path, row in (("booth", booth), ("shipments", ship), ("promotions", promo)):
        changed = await api.patch(url(event, f"/{path}/{row['id']}"), json={"status": "not_needed"}, headers=head["marketing"])
        assert changed.status_code == 200, changed.text
    view = (await api.get(url(event), headers=head["ae"])).json()
    s = view["summary"]
    assert (s["booth_total"], s["shipments_open"], s["promotion_total"]) == (0, 0, 0)
    await db_session.refresh(event)
    assert {g["key"] for g in await readiness.gaps_of(db_session, event, TODAY)}.isdisjoint({"booth_undecided", "shipments_late", "promotion_open"})
    assert (await sent_to_agent(db_session, event))["booth"]["items"] == []


async def test_tasks_close_while_a_section_is_not_applicable_and_come_back(api, db_session):
    users, head = await actors(db_session)
    event = await an_event(db_session, name="Test Summit")
    await switch(db_session, users["admin"])
    item = (await api.post(url(event, "/booth"), json={"group": "Structure", "name": "Banner", "owner_id": str(users["ae"]), "due_date": "2026-11-25"}, headers=head["marketing"])).json()["booth"][0]
    assert [r.status for r in await tasks_of(db_session, "booth", item["id"])] == ["open"]
    await na(api, event, "booth", head["marketing"])
    assert [r.status for r in await tasks_of(db_session, "booth", item["id"])] == ["completed"]
    await na(api, event, "booth", head["marketing"], on=False)
    assert "open" in [r.status for r in await tasks_of(db_session, "booth", item["id"])]


async def test_goodies_not_applicable_silences_the_shortfall_alert_and_frees_the_stock(db_session):
    owner = await make_user(db_session, role="marketing")
    event = await an_event(db_session, "Close", 20, created_by_id=owner)
    stock = await goodies.add_item(db_session, InventoryCreate(item="Kit bag", location="sf_office", quantity=5), NOW)
    await goodies.allocate(db_session, event.id, AllocationCreate(item_id=stock.id, qty=8), NOW)
    rule = catalog.BY_KEY["goodies_shortfall"]
    now = datetime(2026, 11, 15, 12, tzinfo=timezone.utc)
    assert len(await run_checks(db_session, [(rule, {**rule.defaults()})], now)) == 1
    event.logistics_not_applicable = ["goodies"]
    await db_session.flush()
    assert await run_checks(db_session, [(rule, {**rule.defaults()})], now) == []
    assert (await goodies.upcoming_allocated(db_session, TODAY)).get(stock.id, 0) == 0


async def test_the_brief_pack_says_nothing_about_a_not_applicable_section(api, db_session):
    users, head = await actors(db_session)
    event = await an_event(db_session)
    await db_session.commit()
    await api.post(url(event, "/travellers"), json={"user_id": str(users["ae"])}, headers=head["marketing"])
    await api.post(url(event, "/shipments"), json={"carrier": "DHL"}, headers=head["marketing"])
    assert (await sent_to_agent(db_session, event))["logistics"]["travel"]
    await na(api, event, "travel", head["marketing"])
    await db_session.refresh(event)
    sent = await sent_to_agent(db_session, event)
    assert sent["logistics"]["travel"] == [] and sent["logistics"]["not_applicable_sections"] == ["travel"] and len(sent["logistics"]["shipments"]) == 1


async def test_a_not_applicable_section_and_value_cost_nothing_in_the_spend_view_and_the_results_review(api, db_session):
    from gtm.modules.events import results_review_data, spend

    users, head = await actors(db_session)
    event = await an_event(db_session)
    await db_session.commit()
    await api.post(url(event, "/booth"), json={"group": "Structure", "name": "Banner", "amount": "50", "currency": "usd"}, headers=head["marketing"])
    ship = (await api.post(url(event, "/shipments"), json={"carrier": "DHL", "amount": "30", "currency": "usd"}, headers=head["marketing"])).json()["shipments"][0]

    async def cost():
        row = next(e for e in (await spend.build(db_session)).events if e.id == event.id)
        await db_session.refresh(event)
        return {c.category: [(a.currency, a.amount_cents) for a in c.amounts] for c in row.logistics if c.amounts}, await results_review_data.logistics_cost(db_session, event)

    page, review = await cost()
    assert page == {"booth": [("USD", 5000)], "shipping": [("USD", 3000)]} and review == {"booth": {"USD": 5000}, "shipping": {"USD": 3000}}
    await api.patch(url(event, f"/shipments/{ship['id']}"), json={"status": "not_needed"}, headers=head["marketing"])  # one value
    await na(api, event, "booth", head["marketing"])  # a whole section
    assert await cost() == ({}, {})
