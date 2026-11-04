"""The general rules for what's sales work: no account or deal, nobody outside Beacon, and system tasks on customers."""
from __future__ import annotations

import json
from datetime import timedelta

from sqlalchemy import func, select, text

from gtm.modules.alerts import trends
from gtm.modules.dealcycle import meetings as cycle
from gtm.modules.dealcycle.models import MeetingStateRecord
from gtm.modules.deals.models import DealRecord
from gtm.modules.meetings import work
from gtm.modules.migration.history_fields import _follow_up_task
from gtm.platform.clock import local_day
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, insert_row, make_account, make_deal, make_prospect, make_user, token_for


def people(*addresses):
    return json.dumps([{"email": address} for address in addresses])


async def _meeting(session, title, at, **columns):
    values = {
        "status": "scheduled", "meeting_type": "discovery", "manually_linked": False, "is_internal": False, "created_at": utc_now_naive(), "scheduled_at": at,
        "external_source": "google_calendar", "attendees": people("ana@prospect.example"), **columns,
    }  # fmt: skip
    return await insert_row(session, "meetings", title=title, **values)


async def _list(api, user, **params):
    query = "&".join(f"{k}={v}" for k, v in {"scope": "team", "limit": 100, "view": "upcoming", **params}.items())
    return (await api.get(f"/api/v2/meetings?{query}", headers=bearer(token_for(user, "ae")))).json()


async def _titles(api, user, **params):
    return sorted(item["title"] for item in (await _list(api, user, **params))["items"])


async def _my_day(api, user):
    return (await api.get("/api/v2/my-day?tz=UTC", headers=bearer(token_for(user, "ae")))).json()


async def _task(session, title, entity_type, entity_id, **columns):
    now = utc_now_naive()
    values = {"status": "open", "priority": "medium", "due_at": now, "created_at": now, "updated_at": now, "task_type": "manual", **columns}
    return await insert_row(session, "tasks", title=title, entity_type=entity_type, entity_id=entity_id, **values)


async def test_a_slot_held_on_the_calendar_isnt_asked_about_and_stays_on_the_calendar(api, db_session):
    rep = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Initech")
    ended, later = utc_now_naive() - timedelta(days=1), utc_now_naive() + timedelta(days=1)
    held = ("HOLD - Initech with Beacon", "Temp Blocker: Initech and Beacon Stage 2", "Placeholder - Initech and Beacon", "Beacon <> Initech | Demo blocker", "Tentative: Initech reconnect", "[Initech] Hold: kickoff prep", "Initech / Block for prep")
    real = ("Discuss blockers with Initech", "Initech stakeholder - review", "Threshold - Initech", "Initech project on hold")
    ids = {title: await _meeting(db_session, title, ended, company_id=account, owner_user_id=rep) for title in (*held, *real)}
    await _meeting(db_session, "Hold: logged as held", ended, company_id=account, owner_user_id=rep, status="completed")
    await _meeting(db_session, "Placeholder - Initech next week", later, company_id=account, owner_user_id=rep)
    await _meeting(db_session, "Placeholder - Hooli demo", ended, owner_user_id=rep)
    await _meeting(db_session, "Hooli demo", ended, owner_user_id=rep)

    assert await _titles(api, rep, view="needs_outcome") == sorted(real)
    day = await _my_day(api, rep)
    assert sorted(m["title"] for m in day["to_close"]) == sorted(real)
    assert [m["title"] for m in day["to_link"]] == ["Hooli demo"]
    # Still on the calendar, and not called hidden: it's only that nobody's asked.
    past = await _list(api, rep, view="past")
    assert {*held, *real, "Hold: logged as held"} <= {item["title"] for item in past["items"]} and past["counts"]["needs_outcome"] == len(real)
    assert all(item["hidden"] is None for item in past["items"] if item["title"] in held)
    assert await _titles(api, rep) == ["Placeholder - Initech next week"]

    # Once the invite has a real name, it's an ordinary meeting.
    await db_session.execute(text("UPDATE meetings SET title = 'Initech kickoff' WHERE id = :id"), {"id": ids["HOLD - Initech with Beacon"]})
    await db_session.commit()
    assert "Initech kickoff" in await _titles(api, rep, view="needs_outcome")


async def test_with_no_account_or_deal_it_waits_in_the_queue_until_someone_links_it(api, db_session):
    rep = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Linked Co", domain="prospect.example")  # Ana's company
    tomorrow = utc_now_naive() + timedelta(days=1)
    await _meeting(db_session, "Linked demo", tomorrow, company_id=account)
    stray = await _meeting(db_session, "Stray call", tomorrow, owner_user_id=rep)
    ended = utc_now_naive() - timedelta(days=1)
    await _meeting(db_session, "Stray call yesterday", ended, owner_user_id=rep)

    assert await _titles(api, rep) == ["Linked demo"]
    assert await _titles(api, rep, view="needs_outcome") == []
    queue = await _list(api, rep, hidden="needs_account")
    assert [item["title"] for item in queue["items"]] == ["Stray call"] and queue["items"][0]["hidden"]["kind"] == "no_account"
    assert queue["needs_account_soon"] == 1
    assert await _titles(api, rep, hidden="only") == []

    await db_session.execute(text("UPDATE meetings SET company_id = :account WHERE id = :id"), {"account": account, "id": stray})
    await db_session.commit()

    assert await _titles(api, rep) == ["Linked demo", "Stray call"]
    assert await _titles(api, rep, hidden="needs_account") == []


async def test_a_deal_alone_is_a_link_and_something_added_by_hand_stays(api, db_session):
    rep = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Deal Co", domain="prospect.example")  # Ana's company
    deal = await make_deal(db_session, account, name="Deal Co - Beacon", stage="demo_done")
    gone = await make_deal(db_session, account, name="Deal Co - deleted", stage="demo_done", deleted_at=utc_now_naive())
    tomorrow = utc_now_naive() + timedelta(days=1)
    await _meeting(db_session, "On a deal", tomorrow, deal_id=deal)
    await _meeting(db_session, "Added by hand", tomorrow, external_source=None, attendees=None, owner_user_id=rep)
    await _meeting(db_session, "On a deleted deal", tomorrow, deal_id=gone)

    assert await _titles(api, rep) == ["Added by hand", "On a deal"]
    assert await _titles(api, rep, hidden="needs_account") == ["On a deleted deal"]


async def test_three_outside_companies_read_as_an_event_in_the_queue(api, db_session):
    rep = await make_user(db_session, role="ae")
    tomorrow = utc_now_naive() + timedelta(days=1)
    await _meeting(db_session, "Board dinner", tomorrow, owner_user_id=rep, attendees=people("a@one.example", "b@two.example", "c@three.example", "me@beacon.li"))
    await _meeting(db_session, "Two companies", tomorrow, owner_user_id=rep, attendees=people("a@one.example", "b@two.example"))

    items = (await _list(api, rep, hidden="needs_account"))["items"]

    assert {item["title"]: item["hidden"]["kind"] for item in items} == {"Board dinner": "many_companies", "Two companies": "no_account"}


async def test_nobody_outside_beacon_is_internal_whatever_the_flag_says(api, db_session):
    rep = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Linked Co")
    tomorrow = utc_now_naive() + timedelta(days=1)
    at = {"company_id": account, "owner_user_id": rep}  # the rep's own calendar, so they're on every one
    await _meeting(db_session, "One to one", tomorrow, attendees=people("a@beacon.li", "b@beaconli.co"), **at)
    await _meeting(db_session, "With a room", tomorrow, attendees=people("a@beacon.li", "c_room@resource.calendar.google.com"), **at)
    await _meeting(db_session, "Prospect in a room", tomorrow, attendees=people("a@beacon.li", "ana@prospect.example", "c_room@resource.calendar.google.com"), **at)
    await _meeting(db_session, "Room only", tomorrow, attendees=people("c_room@resource.calendar.google.com"), **at)
    await _meeting(db_session, "No attendee data", tomorrow, attendees=None, **at)
    await _meeting(db_session, "Empty attendee list", tomorrow, attendees="[]", **at)
    await _meeting(db_session, "Names with no addresses", tomorrow, attendees=json.dumps([{"name": "Ana"}, "someone"]), **at)
    await _meeting(db_session, "Test prospect", tomorrow, attendees=people("a@beacon.li", "a+tp1@beacon.li"), **at)

    assert await _titles(api, rep) == ["Empty attendee list", "Names with no addresses", "No attendee data", "Prospect in a room", "Room only", "Test prospect"]
    left_out = (await _list(api, rep, hidden="only"))["items"]
    assert {item["title"]: item["hidden"]["kind"] for item in left_out} == {"One to one": "internal", "With a room": "internal"}


async def test_a_workspace_internal_domain_counts_as_ours(api, db_session):
    rep = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Linked Co")
    tomorrow = utc_now_naive() + timedelta(days=1)
    await db_session.execute(text("INSERT INTO workspace_settings (id, internal_domains) VALUES (1, CAST(:domains AS jsonb)) ON CONFLICT (id) DO UPDATE SET internal_domains = EXCLUDED.internal_domains"), {"domains": json.dumps(["www.sister.example"])})
    await _meeting(db_session, "With the sister company", tomorrow, attendees=people("a@sister.example", "b@beacon.li"), company_id=account, owner_user_id=rep)

    assert await _titles(api, rep) == []
    assert await _titles(api, rep, hidden="only") == ["With the sister company"]


async def test_one_marked_internal_stays_on_the_internal_list(api, db_session):
    rep = await make_user(db_session, role="ae")
    tomorrow = utc_now_naive() + timedelta(days=1)
    await _meeting(db_session, "All hands", tomorrow, is_internal=True, attendees=people("a@beacon.li"), owner_user_id=rep)

    assert await _titles(api, rep, internal="only") == ["All hands"]
    assert await _titles(api, rep, hidden="needs_account") == []


async def test_they_dont_count(api, db_session):
    rep = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Linked Co")
    now = utc_now_naive()
    held = {"status": "completed", "owner_user_id": rep}
    await _meeting(db_session, "Client call", now - timedelta(days=2), company_id=account, **held)
    await _meeting(db_session, "Internal call", now - timedelta(days=2), company_id=account, attendees=people("a@beacon.li"), **held)
    await _meeting(db_session, "Stray call", now - timedelta(days=2), **held)

    assert (await trends.counts(db_session, now - timedelta(days=7), now))["meetings"] == 1


async def test_my_day_asks_the_owner_to_link_what_sounds_like_a_sale_and_never_asks_what_happened(api, db_session):
    rep, other = await make_user(db_session, role="ae"), await make_user(db_session, role="ae")
    day = local_day("UTC")
    soon = day.now + timedelta(days=2)
    await _meeting(db_session, "Acme intro", soon, owner_user_id=rep)
    gone = await _meeting(db_session, "Globex demo", day.start - timedelta(hours=2), owner_user_id=rep)
    await _meeting(db_session, "Dentist", soon, owner_user_id=rep)
    await _meeting(db_session, "Initech demo", soon, owner_user_id=other)
    await _meeting(db_session, "Event demo", soon, owner_user_id=rep, attendees=people("a@one.example", "b@two.example", "c@three.example"))
    await _meeting(db_session, "Far off demo", day.now + timedelta(days=30), owner_user_id=rep)
    await _meeting(db_session, "Last week's demo", day.now - timedelta(days=10), owner_user_id=rep)
    await _meeting(db_session, "Old demo", day.now - timedelta(days=20), owner_user_id=rep)

    body = await _my_day(api, rep)

    assert [item["title"] for item in body["to_link"]] == ["Last week's demo", "Globex demo", "Acme intro"]
    assert body["to_close"] == [] and body["meetings"] == []

    ignored = await api.post(f"/api/v2/meetings/{gone}/ignore", json={"span": "one"}, headers=bearer(token_for(rep, "ae")))
    assert ignored.status_code == 200
    assert [item["title"] for item in (await _my_day(api, rep))["to_link"]] == ["Last week's demo", "Acme intro"]


async def test_what_sounds_like_a_sale_stays_on_the_list_asking_to_be_linked_and_counts_for_nothing_yet(api, db_session):
    rep = await make_user(db_session, role="ae")
    now = utc_now_naive()
    soon, gone = now + timedelta(hours=2), now - timedelta(days=2)
    intro = await _meeting(db_session, "Acme | Introduction", soon, owner_user_id=rep)
    await _meeting(db_session, "Acme walkthrough", soon + timedelta(hours=1), owner_user_id=rep)
    await _meeting(db_session, "Dentist", soon, owner_user_id=rep)
    await _meeting(db_session, "Weekly POC standup", soon, owner_user_id=rep, external_source_id=f"gcal:series_{soon:%Y%m%dT%H%M%SZ}")
    await _meeting(db_session, "Event demo", soon, owner_user_id=rep, attendees=people("a@one.example", "b@two.example", "c@three.example"))
    await _meeting(db_session, "Internal demo", soon, owner_user_id=rep, attendees=people("a@beacon.li", "b@beacon.li"))
    await _meeting(db_session, "Globex demo", gone, owner_user_id=rep, status="completed")
    await _meeting(db_session, "Initech demo", gone, owner_user_id=rep)

    upcoming = await _list(api, rep)
    assert sorted(item["title"] for item in upcoming["items"]) == ["Acme walkthrough", "Acme | Introduction"]
    assert {item["hidden"]["kind"] for item in upcoming["items"]} == {"no_account"} and upcoming["next"]["id"] == str(intro)

    assert sorted(item["title"] for item in (await _list(api, rep, view="past"))["items"]) == ["Globex demo", "Initech demo"]
    needs = await _list(api, rep, view="needs_outcome")
    assert needs["items"] == [] and needs["counts"]["needs_outcome"] == 0

    assert (await trends.counts(db_session, now - timedelta(days=7), now))["meetings"] == 0
    assert await db_session.scalar(select(func.count()).select_from(MeetingStateRecord)) == 0

    ignored = await api.post(f"/api/v2/meetings/{intro}/ignore", json={"span": "forever"}, headers=bearer(token_for(rep, "ae")))
    assert ignored.status_code == 200
    assert [item["title"] for item in (await _list(api, rep))["items"]] == ["Acme walkthrough"]


async def test_the_deal_cycle_still_links_by_title_but_leaves_internal_and_unmatched_calls(api, db_session):
    rep = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Named Account", assigned_to_id=rep)
    now = utc_now_naive()
    soon = now + timedelta(days=1)
    await _meeting(db_session, "Named Account demo", soon, external_source_id="gcal:named")
    await _meeting(db_session, "Unknown company demo", soon, external_source_id="gcal:unknown")
    await _meeting(db_session, "Named Account catch up", soon, external_source_id="gcal:ours", attendees=people("a@beacon.li", "b@beacon.li"))

    assert await cycle.scan_booked(db_session, now) == 1

    states = (await db_session.scalars(select(MeetingStateRecord))).all()
    assert len(states) == 1
    deals = (await db_session.scalars(select(DealRecord).where(DealRecord.company_id == account))).all()
    assert [deal.id for deal in deals] == [states[0].deal_id]


async def test_the_reminder_doesnt_skip_a_calendar_event_for_having_no_account_saved(api, db_session):
    tomorrow = utc_now_naive() + timedelta(days=1)
    await _meeting(db_session, "Unlinked", tomorrow, external_source_id="gcal:unlinked")
    await _meeting(db_session, "Ours", tomorrow, external_source_id="gcal:ours", attendees=people("a@beacon.li"))

    assert await work.hidden_source_ids(db_session, ["gcal:unlinked", "gcal:ours"]) == {"gcal:ours"}


async def _customer(session, name="Customer Co"):
    account = await make_account(session, name=name)
    deal = await make_deal(session, account, name=f"{name} - Beacon", stage="closed_won")
    return account, deal


async def test_the_systems_push_on_a_customer_leaves_the_lists_and_what_a_person_made_stays(api, db_session):
    rep = await make_user(db_session, role="ae")
    customer, won = await _customer(db_session)
    person = await make_prospect(db_session, customer, first_name="Cal", last_name="Client")
    live = await make_account(db_session, name="Live Co")
    await make_deal(db_session, live, name="Live Co - Beacon", stage="demo_done")
    await make_deal(db_session, live, name="Live Co - first", stage="closed_won")
    prospect = await make_prospect(db_session, live, first_name="Pat", last_name="Prospect")
    # Both accounts are the rep's: My day lists only an account's own SDR's and AE's work (spec 53.4).
    await db_session.execute(text("UPDATE companies SET assigned_to_id = :rep WHERE id IN (:a, :b)"), {"rep": rep, "a": customer, "b": live})
    mine = {"assigned_to_id": rep}
    left = {"task_type": "system", "source": "outreach", "recommended_action": "follow_up_personally", **mine}
    await _task(db_session, "Follow up on the customer", "contact", person, **left)
    await _task(db_session, "Follow up on the open account", "contact", prospect, **left)
    await _task(db_session, "Commitment on the won deal", "deal", won, **{**left, "recommended_action": "deal_commitment"})
    await _task(db_session, "A person's task on the customer", "contact", person, **mine)

    queue = (await api.get("/api/v2/tasks/queue?scope=mine&limit=100", headers=bearer(token_for(rep, "ae")))).json()
    titles = sorted(item["title"] for item in queue["items"])
    assert titles == ["A person's task on the customer", "Follow up on the open account"]

    day = await _my_day(api, rep)
    assert sorted(item["title"] for item in day["tasks"]) == titles


async def test_with_system_tasks_on_a_won_deals_handoff_stays_and_the_push_doesnt(api, db_session, monkeypatch):
    from gtm.platform.config import get_settings

    monkeypatch.setattr(get_settings(), "enable_system_tasks", True)
    rep = await make_user(db_session, role="ae")
    _, won = await _customer(db_session)
    await _task(db_session, "Hand over to delivery", "deal", won, task_type="system", system_key="deal_closed_won_handoff", assigned_to_id=rep)
    await _task(db_session, "Move deal to the next stage", "deal", won, task_type="system", system_key="deal_stage_move", assigned_to_id=rep)

    queue = (await api.get("/api/v2/tasks/queue?scope=mine&limit=100", headers=bearer(token_for(rep, "ae")))).json()

    assert [item["title"] for item in queue["items"]] == ["Hand over to delivery"]


async def test_nothing_new_is_raised_on_a_customer(api, db_session):
    from app.services.system_task_store import _upsert_system_task

    customer, won = await _customer(db_session)
    person = await make_prospect(db_session, customer, first_name="Cal", last_name="Client")
    live = await make_account(db_session, name="Live Co")
    open_deal = await make_deal(db_session, live, name="Live Co - Beacon", stage="demo_done")
    common = {"title": "Move it along", "description": "", "priority": "medium", "source": "playbook", "recommended_action": None}

    assert await _upsert_system_task(db_session, entity_type="deal", entity_id=won, system_key="deal_stage_move", **common) is None
    assert await _upsert_system_task(db_session, entity_type="contact", entity_id=person, system_key="contact_nudge", **common) is None
    assert await _upsert_system_task(db_session, entity_type="company", entity_id=customer, system_key="company_nudge", **common) is None
    assert await _upsert_system_task(db_session, entity_type="deal", entity_id=won, system_key="deal_closed_won_handoff", **common) is not None
    assert await _upsert_system_task(db_session, entity_type="deal", entity_id=open_deal, system_key="deal_stage_move", **common) is not None


async def test_the_migration_doesnt_leave_a_follow_up_on_a_customer(api, db_session):
    customer, _ = await _customer(db_session)
    person = await make_prospect(db_session, customer, first_name="Cal", last_name="Client")
    row = (await db_session.execute(text("SELECT id, first_name, last_name, email, sdr_id, assigned_to_id FROM contacts WHERE id = :id"), {"id": person})).one()

    assert await _follow_up_task(db_session, None, row, person, utc_now_naive()) is False
