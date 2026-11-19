"""An account's status is worked out unless a person decided it, and an event never overwrites their decision: it asks them."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, text

from app.services.account_status import should_advance_account_status
from gtm.modules.accounts import upkeep
from gtm.modules.accounts.geo import continent_expr
from gtm.modules.accounts.models import AccountRecord
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import add_activity, bearer, make_account, make_deal, make_prospect, make_user, token_for


async def meeting(session, company: uuid.UUID | None, *, at: datetime, status: str = "scheduled", deal: uuid.UUID | None = None, internal: bool = False, created: datetime | None = None) -> uuid.UUID:
    made = uuid.uuid4()
    now = created or utc_now_naive()
    await session.execute(
        text("INSERT INTO meetings (id, title, company_id, deal_id, scheduled_at, status, meeting_type, is_internal, manually_linked, created_at, updated_at) VALUES (:id, 'Meeting', :company, :deal, :at, :status, 'demo', :internal, false, :now, :now)"),
        {"id": made, "company": company, "deal": deal, "at": at, "status": status, "internal": internal, "now": now},
    )
    return made


async def listed(api, token: str, **params: Any) -> dict[str, str | None]:
    response = await api.get("/api/v2/accounts", params={"limit": 100, "origin": "all", **params}, headers=bearer(token))
    assert response.status_code == 200, response.text
    return {item["name"]: item["account_status"] for item in response.json()["items"]}


async def test_status_is_worked_out_in_order_and_a_persons_decision_comes_first(api, db_session):
    admin = await make_user(db_session, role="admin", name="Status Admin")
    token = token_for(admin)
    soon, ago = utc_now_naive() + timedelta(days=2), utc_now_naive() - timedelta(days=5)

    async def account(name: str, **fields: Any) -> uuid.UUID:
        return await make_account(db_session, name=name, domain=f"{name.lower().replace(' ', '-')}.com", assigned_to_id=admin, **fields)

    # What each reads, from the top of the order down. What's stored doesn't count unless a person decided it.
    won = await account("Won Co", account_status="in_pipeline")
    await make_deal(db_session, won, name="Won", stage="closed_won")
    await meeting(db_session, won, at=soon)
    # A deal at Demo scheduled or later is In Pipeline even with its own meeting coming up (19 Nov: the future meeting used to outrank it).
    booked = await account("Booked Co", account_status="in_progress")
    await make_deal(db_session, booked, name="Booked", stage="demo_scheduled")
    await meeting(db_session, booked, at=soon)
    # A deal still at Discovery is a first conversation: the meeting coming up still reads Meeting Booked.
    discovery = await account("Discovery Co")
    await make_deal(db_session, discovery, name="Discovery", stage="discovery_scheduled")
    await meeting(db_session, discovery, at=soon)
    discovery_idle = await account("Discovery Idle Co")
    await make_deal(db_session, discovery_idle, name="Discovery idle", stage="discovery_done")
    pipeline = await account("Pipeline Co")
    await make_deal(db_session, pipeline, name="Open", stage="demo_done")
    stale = await account("Stale Co", account_status="in_pipeline")
    await make_deal(db_session, stale, name="Later", stage="reprospect")
    held = await account("Held Co", account_status="meeting_booked")
    await meeting(db_session, held, at=ago, status="completed")
    unlogged = await account("Unlogged Co", account_status="meeting_booked")
    await meeting(db_session, unlogged, at=ago)
    worked = await account("Worked Co")
    await add_activity(db_session, type="email", contact_id=await make_prospect(db_session, worked, first_name="Dana"), created_at=utc_now_naive() - timedelta(days=30))
    idle = await account("Idle Co", account_status="in_progress")
    await add_activity(db_session, type="email", contact_id=await make_prospect(db_session, idle, first_name="Sam"), created_at=utc_now_naive() - timedelta(days=200))
    internal = await account("Internal Co")
    await meeting(db_session, internal, at=soon, internal=True)
    # A person's decision outranks everything, a live deal and a meeting included.
    decided = await account("Decided Co", account_status="cold")
    await make_deal(db_session, decided, name="Deal", stage="demo_done")
    await meeting(db_session, decided, at=soon)
    on_a_deal = await account("Meeting On Deal Co")
    deal = await make_deal(db_session, on_a_deal, name="Via deal", stage="closed_lost")
    await meeting(db_session, None, at=soon, deal=deal)
    await db_session.commit()

    shown = await listed(api, token)
    assert shown["Won Co"] == "customer"
    assert shown["Booked Co"] == "in_pipeline"
    assert shown["Discovery Co"] == "meeting_booked"
    assert shown["Discovery Idle Co"] == "in_pipeline"  # any open deal still counts when no meeting is coming up
    assert shown["Pipeline Co"] == "in_pipeline"
    assert shown["Stale Co"] is None
    assert shown["Held Co"] == "meeting_done"
    assert shown["Unlogged Co"] is None
    assert shown["Worked Co"] == "in_progress"
    assert shown["Idle Co"] is None
    assert shown["Internal Co"] is None
    assert shown["Decided Co"] == "cold"
    assert shown["Meeting On Deal Co"] == "meeting_booked"

    # The filter finds what the column says, and the account's own page agrees.
    assert set(await listed(api, token, status="meeting_booked")) == {"Discovery Co", "Meeting On Deal Co"}
    assert {"Booked Co", "Pipeline Co", "Discovery Idle Co"} <= set(await listed(api, token, status="in_pipeline"))
    assert set(await listed(api, token, status="customer")) == {"Won Co"}
    assert {"Stale Co", "Unlogged Co", "Idle Co", "Internal Co"} <= set(await listed(api, token, status="unset"))
    assert "Decided Co" not in await listed(api, token, status="in_pipeline")
    page = await api.get(f"/api/v2/accounts/{won}", headers=bearer(token))
    assert page.json()["account_status"] == "customer"


def test_no_event_overwrites_a_persons_decision():
    for decision in ("not_a_fit", "dnd", "reach_out_later", "cold"):
        for event in ("in_progress", "meeting_booked", "meeting_done", "in_pipeline"):
            assert not should_advance_account_status(decision, event), (decision, event)
    assert should_advance_account_status(None, "in_progress")
    assert should_advance_account_status("in_progress", "in_pipeline")
    assert not should_advance_account_status("in_pipeline", "in_progress")


async def tasks_on(session, company: uuid.UUID) -> list[Any]:
    return (await session.execute(text("SELECT title, status, assigned_to_id, recommended_action, system_key FROM tasks WHERE entity_id = :c ORDER BY created_at"), {"c": company})).all()


async def test_an_event_on_a_decided_account_asks_its_owner_once_and_their_answer_stands(db_session, monkeypatch):
    monkeypatch.setattr(upkeep, "FROM", utc_now_naive() - timedelta(days=1))
    now = utc_now_naive()
    ae = await make_user(db_session, role="ae", name="Decided AE")
    company = await make_account(db_session, name="Calero Test", domain="calero-test.com", assigned_to_id=ae, sdr_id=await make_user(db_session, role="sdr", name="Decided SDR"), account_status="cold")
    deal = await make_deal(db_session, company, name="New deal", stage="demo_done")

    assert (await upkeep.run(db_session, now))["asked"] == 1
    made = await tasks_on(db_session, company)
    assert [(row.title, row.status, row.assigned_to_id, row.recommended_action) for row in made] == [("A deal opened on Calero Test, which is marked Cold. Change its status?", "open", ae, "review_account_status")]
    assert await db_session.scalar(select(AccountRecord.account_status).where(AccountRecord.id == company)) == "cold"

    # Run again it's the same task, and a second event waits while one is open.
    await meeting(db_session, company, at=now + timedelta(days=2))
    assert (await upkeep.run(db_session, now))["asked"] == 0
    assert len(await tasks_on(db_session, company)) == 1

    # They keep it: that same event never asks again, and the next one can.
    await db_session.execute(text("UPDATE tasks SET status = 'completed' WHERE entity_id = :c"), {"c": company})
    assert (await upkeep.run(db_session, now))["asked"] == 1
    latest = await tasks_on(db_session, company)
    assert len(latest) == 2 and latest[1].title == "A meeting was booked with Calero Test, which is marked Cold. Change its status?"
    await db_session.execute(text("UPDATE tasks SET status = 'completed' WHERE entity_id = :c"), {"c": company})
    assert (await upkeep.run(db_session, now))["asked"] == 0
    assert (await db_session.scalar(select(AccountRecord.account_status).where(AccountRecord.id == company))) == "cold" and deal


async def test_a_positive_reply_asks_and_changing_the_status_closes_the_task(db_session, monkeypatch):
    monkeypatch.setattr(upkeep, "FROM", utc_now_naive() - timedelta(days=1))
    now = utc_now_naive()
    annie = await make_user(db_session, role="admin", name="The Reviewer", email=upkeep.ANNIE)
    company = await make_account(db_session, name="Nobody Owns", domain="nobody-owns.com", account_status="dnd")
    contact = await make_prospect(db_session, company, first_name="Dana")
    await add_activity(db_session, type="email", contact_id=contact, created_at=now, metadata={"event": "reply_received", "touch_outcome": "negative"})
    assert (await upkeep.run(db_session, now))["asked"] == 0
    await add_activity(db_session, type="email", contact_id=contact, created_at=now, metadata={"event": "reply_received", "touch_outcome": "positive"})

    assert (await upkeep.run(db_session, now))["asked"] == 1
    made = await tasks_on(db_session, company)
    assert (made[0].title, made[0].assigned_to_id) == ("Someone at Nobody Owns replied positively, and it's marked DND. Change its status?", annie)

    await db_session.execute(text("UPDATE companies SET account_status = NULL WHERE id = :c"), {"c": company})
    assert (await upkeep.run(db_session, now))["settled"] == 1
    assert (await tasks_on(db_session, company))[0].status == "completed"


async def test_nothing_from_before_it_began_is_raised_and_undecided_accounts_are_left_alone(db_session, monkeypatch):
    now = utc_now_naive()
    monkeypatch.setattr(upkeep, "FROM", now + timedelta(days=1))
    held = await make_account(db_session, name="Old Deal", domain="old-deal.com", account_status="cold")
    await make_deal(db_session, held, name="Old", stage="demo_done")
    assert (await upkeep.run(db_session, now))["asked"] == 0

    monkeypatch.setattr(upkeep, "FROM", now - timedelta(days=1))
    undecided = await make_account(db_session, name="Undecided", domain="undecided-co.com", account_status="in_progress")
    await make_deal(db_session, undecided, name="New", stage="demo_done")
    await upkeep.run(db_session, now)
    assert await tasks_on(db_session, undecided) == []


async def test_a_new_deals_owners_fill_only_an_empty_ae_and_sdr(db_session, monkeypatch):
    monkeypatch.setattr(upkeep, "FROM", utc_now_naive() - timedelta(days=1))
    now = utc_now_naive()
    deal_ae, deal_sdr, kept = await make_user(db_session, role="ae", name="Deal AE"), await make_user(db_session, role="sdr", name="Deal SDR"), await make_user(db_session, role="ae", name="Kept AE")
    empty = await make_account(db_session, name="Empty Owner", domain="empty-owner.com")
    await make_deal(db_session, empty, name="Deal", stage="demo_done", assigned_to_id=deal_ae, sdr_id=deal_sdr)
    has_one = await make_account(db_session, name="Has AE", domain="has-ae.com", assigned_to_id=kept)
    await make_deal(db_session, has_one, name="Deal", stage="demo_done", assigned_to_id=deal_ae)

    assert (await upkeep.run(db_session, now))["owners"] == 2
    db_session.expire_all()
    first = await db_session.get(AccountRecord, empty)
    assert (first.assigned_to_id, first.sdr_id, first.assigned_rep) == (deal_ae, deal_sdr, "Deal AE")
    assert (await db_session.get(AccountRecord, has_one)).assigned_to_id == kept


async def test_filters_read_what_the_crm_knows(api, db_session):
    admin = await make_user(db_session, role="admin", name="Filter Admin")
    token = token_for(admin)
    sdr = await make_user(db_session, role="sdr", name="Zanzibar Quill")

    async def names(**params: Any) -> set[str]:
        return set(await listed(api, token, **params))

    # Search finds an owner by their real name, when the stored copy is blank and for an SDR.
    no_copy = await make_account(db_session, name="No Copy", domain="no-copy.com", assigned_to_id=await make_user(db_session, role="ae", name="Quentin Marsh"))
    await db_session.execute(text("UPDATE companies SET assigned_rep = NULL WHERE id = :c"), {"c": no_copy})
    await make_account(db_session, name="Has SDR", domain="has-sdr.com", sdr_id=sdr)
    # An event a person went to counts for the account.
    through_person = await make_account(db_session, name="Through Person", domain="through-person.com", assigned_to_id=admin)
    await make_prospect(db_session, through_person, first_name="Dana", events=["Pulse London"])
    await make_account(db_session, name="No Event", domain="no-event.com", assigned_to_id=admin)
    # Older accounts say just "Events", with the event on the account.
    await make_account(db_session, name="Bare Events", domain="bare-events.com", marketing_channel="Events", events=["Pulse London"], assigned_to_id=admin)
    # A live deal says where it is in the journey, whatever Recotap thinks.
    open_journey = await make_account(db_session, name="Open Journey", domain="open-journey.com", assigned_to_id=admin)
    await make_deal(db_session, open_journey, name="Open", stage="demo_done")
    won_journey = await make_account(db_session, name="Won Journey", domain="won-journey.com", assigned_to_id=admin)
    await make_deal(db_session, won_journey, name="Won", stage="closed_won")
    # Set aside.
    marked = await make_account(db_session, name="Marked", domain="marked-co.com", assigned_to_id=admin, disposition="do_not_target")
    later = await make_account(db_session, name="Later Set", domain="later-set.com", assigned_to_id=admin)
    await db_session.execute(
        text("INSERT INTO sourcing_accounts (id, section, motion, domain, company_name, company_id, status, ignore_reason, review_after, research, research_history, routing_notes, review_loop_state, created_at, updated_at) VALUES (:id, 'sales', 'M1', 'later-set.com', 'Later Set', :c, 'ignored', 'review_later', :on, '{}', '[]', '[]', 'none', now(), now())"),
        {"id": uuid.uuid4(), "c": later, "on": date.today() + timedelta(days=30)},
    )
    await db_session.commit()

    assert await names(q="Quentin Marsh") == {"No Copy"} and await names(q="Zanzibar") == {"Has SDR"}
    assert {"Through Person", "Bare Events"} <= await names(event="Pulse London")
    assert "No Event" not in await names(event="Pulse London")
    assert "Through Person" not in await names(event="__empty__") and "No Event" in await names(event="__empty__")
    assert "Bare Events" in await names(channel="events:Pulse London") and "No Event" not in await names(channel="events:Pulse London")
    assert "Open Journey" in await names(journey="Opportunity") and "Won Journey" in await names(journey="Customer")
    assert await names(set_aside="do_not_target") == {"Marked"} and await names(set_aside="review_later") == {"Later Set"} and marked


async def test_headquarters_are_read_past_states_and_notes(db_session):
    for text_, continent in (("New York, NY", "north_america"), ("Chicago, IL", "north_america"), ("Boston, Massachusetts", "north_america"), ("United States (exact city not confirmed from available data)", "north_america"), ("Chicago, USA (inferred from SilkRoad heritage; not confirmed)", "north_america"), ("Lahore, Pakistan (with US and UAE presence)", "asia"), ("London, United Kingdom", "europe"), ("Bengaluru, IN", "other"), ("Somewhere Odd", "other")):
        assert await db_session.scalar(select(continent_expr(func.cast(text_, AccountRecord.headquarters.type)))) == continent, text_
    assert await db_session.scalar(select(continent_expr(func.cast("", AccountRecord.headquarters.type)))) is None
