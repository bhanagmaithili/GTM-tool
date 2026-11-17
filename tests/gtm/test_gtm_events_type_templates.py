"""E4 (G-21): roundtables and webinars have their own checklist template, stage labels and gates. Sends nothing; no tradeshow rule changes."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import text

from gtm.modules.events import checklist, logistics_service, stages
from gtm.modules.events import vocabulary as v
from gtm.modules.events.logistics_overview import overview
from gtm.modules.events.schemas import EventChange
from gtm.platform.errors import Unprocessable
from tests.gtm.events_go import grant_go
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_events_foundation import actor_of, approved_finance, new_event

NOW = datetime(2026, 11, 15, 12, 0)
# What a roundtable or webinar must never ask for (booth, shipping, travel, goodies).
BOOTH_WORDS = re.compile(r"booth|shipping|shipment|traveller|travel|visa|goodie|gift|artwork|backdrop", re.I)


async def keys_in_db(session, event_type):
    return [r[0] for r in (await session.execute(text("SELECT key FROM event_checklist_templates WHERE type = :t ORDER BY sort"), {"t": event_type})).all()]


async def run_through_the_stages(session, event, admin_id):
    """Close each stage's required items, finance-approve it, and move it up to Done. Returns the stages it went through."""
    admin = await actor_of(session, admin_id)
    seen = []
    await grant_go(session, event)
    for target in v.STATUSES[1:]:
        for item in checklist.open_required(await checklist.items(session, event.id), event.status):
            await checklist.change(session, event, item.id, {"status": "done"}, NOW)
        if target == v.CONFIRMED:
            await approved_finance(session, event, admin)  # no agreement is attached: a roundtable or webinar needs none
        await stages.move(session, event, target, admin_id, NOW)
        seen.append(event.status)
    return seen


@pytest.mark.parametrize("event_type", ["roundtable", "webinar"])
async def test_the_seeded_template_is_data_with_valid_stages_unique_keys_and_no_booth_work(db_session, event_type):
    rows = (await db_session.execute(text('SELECT stage, key, label, "group", required FROM event_checklist_templates WHERE type = :t'), {"t": event_type})).all()
    assert rows and len({r.key for r in rows}) == len(rows)
    assert {r.stage for r in rows} <= set(v.STATUSES) and {r.stage for r in rows} >= {"Proposed", "Qualified", "Approved", "Confirmed", "Done"}
    assert not [r.key for r in rows if BOOTH_WORDS.search(r.label) or BOOTH_WORDS.search(r.group or "")]
    assert (await checklist.template_for(db_session, event_type))[0]["key"] == "fit_summary"
    assert await keys_in_db(db_session, "tradeshow") == []  # the tradeshow keeps the default list in code
    assert {e["key"] for e in await checklist.template_for(db_session, "tradeshow")} == {e["key"] for e in v.DEFAULT_TEMPLATE}


async def test_a_fireside_roundtable_has_the_roundtable_checklist_and_goes_through_every_stage(db_session):
    admin = await make_user(db_session, role="admin")
    event = await new_event(db_session, admin, name="Fireside Night", type="roundtable", format="Fireside chat")
    assert (event.type, event.format) == ("roundtable", "Fireside chat")
    made = await checklist.generate(db_session, event, NOW)
    assert made == len(await keys_in_db(db_session, "roundtable")) and await checklist.generate(db_session, event, NOW) == 0
    items = {i.template_key: i for i in await checklist.items(db_session, event.id)}
    assert {"venue_shortlist", "speakers_confirmed", "guest_invites", "agenda", "catering", "run_sheet", "follow_up_tasks"} <= set(items)
    assert not [k for k, i in items.items() if BOOTH_WORDS.search(i.label) or BOOTH_WORDS.search(i.group or "")]
    assert items["guest_invites"].due_date == date(2026, 12, 1) - timedelta(days=28)
    assert items["thank_you_drafts"].due_date > date(2026, 12, 1)  # follow-up is after the event
    with pytest.raises(Unprocessable, match="Proposed can't close while required checklist items are open: Record the expected cost"):
        await stages.move(db_session, event, "Qualified", admin, NOW)
    assert await run_through_the_stages(db_session, event, admin) == list(v.STATUSES[1:]) and event.status == "Done"


async def test_the_format_label_changes_neither_the_type_nor_the_template(db_session):
    admin = await make_user(db_session, role="admin")
    plain = await new_event(db_session, admin, name="Plain", type="roundtable")
    labelled = await new_event(db_session, admin, name="Labelled", type="roundtable", format=" Dinner ")
    await checklist.generate(db_session, plain, NOW)
    await checklist.generate(db_session, labelled, NOW)
    assert labelled.format == "Dinner" and plain.format is None
    assert [i.template_key for i in await checklist.items(db_session, plain.id)] == [i.template_key for i in await checklist.items(db_session, labelled.id)]
    from gtm.modules.events import service

    await service.change(db_session, labelled.id, EventChange(format="Fireside chat"), NOW)
    assert (labelled.type, labelled.format) == ("roundtable", "Fireside chat")
    await service.change(db_session, labelled.id, EventChange(format=" "), NOW)
    assert labelled.format is None
    assert "Fireside chat" in v.FORMAT_SUGGESTIONS and set(v.FORMAT_SUGGESTIONS) == {"Roundtable", "Fireside chat", "Dinner"}


async def test_a_webinar_has_its_own_checklist_and_goes_through_every_stage(db_session):
    admin = await make_user(db_session, role="admin")
    event = await new_event(db_session, admin, name="Launch Webinar", type="webinar", city=None)
    await checklist.generate(db_session, event, NOW)
    items = {i.template_key: i for i in await checklist.items(db_session, event.id)}
    assert {"platform", "registration_page", "speakers_hosts", "promotion_drafts", "reminders", "dry_run", "recording_setup", "follow_up_attendees"} <= set(items)
    assert not [k for k, i in items.items() if BOOTH_WORDS.search(i.label) or BOOTH_WORDS.search(i.group or "")]
    assert "drafts only" in items["promotion_drafts"].label  # nothing sends from the checklist
    assert await run_through_the_stages(db_session, event, admin) == list(v.STATUSES[1:])
    assert all(i.status == "done" for i in await checklist.items(db_session, event.id) if i.required)


async def test_confirmed_asks_a_tradeshow_for_the_agreement_but_a_roundtable_or_webinar_only_for_finance(db_session):
    admin = await make_user(db_session, role="admin")
    for event_type, blockers in (("tradeshow", ["a finance approval", "the agreement attached"]), ("roundtable", ["a finance approval"]), ("webinar", ["a finance approval"])):
        event = await new_event(db_session, admin, name=f"Gate {event_type}", type=event_type)
        assert await stages.confirmed_gate(db_session, event) == blockers


async def test_no_booth_items_are_made_for_a_roundtable_or_webinar_but_a_tradeshow_still_gets_them(db_session):
    admin = await make_user(db_session, role="admin")
    for event_type, expected in (("roundtable", 0), ("webinar", 0), ("tradeshow", len(__import__("gtm.modules.events.logistics_templates", fromlist=["x"]).BOOTH_TEMPLATE))):
        event = await new_event(db_session, admin, name=f"Booth {event_type}", type=event_type)
        assert await logistics_service.generate_booth(db_session, event.id, NOW) == expected
        assert (await logistics_service.generate_onsite(db_session, event.id, NOW) == 0) is (event_type != "tradeshow")
        assert (await overview(db_session, event.id, True, NOW)).event_type == event_type


async def test_the_event_page_and_list_carry_the_stage_labels_and_the_format(api, db_session):
    admin = await make_user(db_session, role="admin")
    headers = bearer(token_for(admin, role="admin"))
    created = await api.post("/api/v2/events", json={"name": "Fireside Two", "type": "roundtable", "format": "Fireside chat"}, headers=headers)
    assert created.status_code in (200, 201), created.text
    event_id = next(row["id"] for row in created.json()["items"] if row["name"] == "Fireside Two")
    detail = (await api.get(f"/api/v2/events/{event_id}/detail", headers=headers)).json()
    assert detail["stage_labels"]["Quoted"] == "Costed" and detail["stage_labels"]["Proposed"] == "Proposed" and set(detail["stage_labels"]) == set(v.STATUSES)
    assert detail["event"]["format"] == "Fireside chat" and detail["event"]["type"] == "roundtable"
    trade = await new_event(db_session, admin, name="Trade Two")
    assert (await api.get(f"/api/v2/events/{trade.id}/detail", headers=headers)).json()["stage_labels"]["Quoted"] == "Quoted"
    listed = (await api.get("/api/v2/events", headers=headers)).json()
    assert {row["name"]: row["format"] for row in listed["items"]}["Fireside Two"] == "Fireside chat"
