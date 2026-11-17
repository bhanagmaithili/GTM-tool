"""Event participation: sweeps through Studio, what's trusted, and what it's used for."""

from __future__ import annotations

import json
import uuid
from datetime import date, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select, text

from gtm.modules.events import brief, service, sweeps
from gtm.modules.events.models import EventParticipationRecord, EventRecord
from gtm.modules.events.schemas import EventChange, EventCreate
from gtm.modules.intent import watchlist
from gtm.modules.intent.models import IntentSignalRecord, IntentWatchRecord
from gtm.modules.sourcing import runs
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.platform.errors import Conflict, Unprocessable
from tests.gtm.factories import bearer, make_account, make_deal, make_prospect, make_user, token_for
from tests.gtm.sourcing_helpers import FakeStudio

NOW = datetime(2026, 10, 29, 12, 0)
TODAY = NOW.date()
WORKFLOW = "6ae517dd097f855ca23d28dc"


@pytest.fixture
def studio() -> FakeStudio:
    return FakeStudio()


async def watched_company(session, domain: str, stage: str = "cold", **deal_columns: Any):
    name = domain.split(".")[0].title()
    company = await make_account(session, name=name, domain=domain)
    deal = await make_deal(
        session,
        company,
        name=f"{name} - Beacon",
        stage=stage,
        stage_entered_at=NOW - timedelta(days=30),
        **deal_columns,
    )
    await watchlist.reconcile(session, NOW)
    return company, deal


async def event(session, actor, name: str = "TSIA World", **fields: Any) -> EventRecord:
    return await service.create(session, actor, EventCreate(name=name, **fields), NOW)


def taking_part(domain: str = "acme.com", **fields: Any) -> dict[str, Any]:
    return {
        "company": "Acme",
        "domain": domain,
        "deal_id": None,
        "segment": "warm",
        "event": "TSIA World",
        "edition_year": 2026,
        "role": "sponsor",
        "event_date": "2026-11-20",
        "source_url": "https://tsia.example/sponsors",
        "matched_on": "domain",
        "matched_text": "acme.com",
        **fields,
    }


def result(*participations: dict[str, Any], **fields: Any) -> dict[str, Any]:
    return {
        "event": "events.participation",
        "participations": list(participations),
        "not_found": ["TSIA 2024 speakers"],
        "health": {"ok": True, "issues": []},
        **fields,
    }


async def swept(
    session, studio: FakeStudio, row: EventRecord, *participations: dict[str, Any], now: datetime = NOW
) -> StudioRunRecord:
    """The tick starts the event's queued sweep, Studio finishes it, and the next tick takes it in."""
    await session.refresh(row)
    run = await session.get(StudioRunRecord, row.last_run_id)
    if run.status == "queued":
        await runs.tick(session, studio, now)
    await session.refresh(run)
    assert run.status == "running", run.error
    studio.finish(run.execution_id, result(*participations))
    await runs.tick(session, studio, now + timedelta(minutes=5))
    await session.refresh(run)
    return run


async def found(session) -> list[EventParticipationRecord]:
    return list(
        (await session.scalars(select(EventParticipationRecord).execution_options(populate_existing=True))).all()
    )


async def test_the_slots_and_seed_events_are_there(db_session):
    slots = {slot.key: slot for slot in (await db_session.scalars(select(StudioJobSlotRecord))).all()}
    assert slots["events.participation"].ready and slots["events.participation"].kind == "workflow"
    assert slots["intent.event_page_finder"].kind == "agent"
    names = {row.name for row in await service.list_events(db_session)}
    assert {"TSIA World Envision", "CCO Summit San Francisco", "TSIA World Interact", "Pavilion CCO events"} <= names
    # No dates are invented, and a migration never starts a run.
    assert all(row.date_start is None for row in await service.list_events(db_session))
    assert await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.job_slot == sweeps.SLOT)) is None


async def test_adding_an_event_sweeps_it_once_with_the_watchlist(db_session, studio):
    user = await make_user(db_session, role="admin")
    company, deal = await watched_company(db_session, "acme.com")
    row = await event(db_session, user, website="tsia.example", date_start=date(2026, 11, 20), location="Las Vegas")
    assert (row.website, row.edition_year) == ("https://tsia.example", 2026)
    assert row.last_swept_at == NOW
    await runs.tick(db_session, studio, NOW)
    workflow, payload = studio.started[-1]
    assert workflow == WORKFLOW
    assert json.loads(payload["events"]) == [
        {"name": "TSIA World", "website": "https://tsia.example", "year": 2026, "date": "2026-11-20"}
    ]
    assert json.loads(payload["data"])["watch"] == [
        {"company": "Acme", "domain": "acme.com", "deal_id": str(deal), "segment": "warm"}
    ]
    assert company


async def test_an_event_with_no_usable_slot_is_kept_and_the_button_says_why(db_session):
    user = await make_user(db_session, role="admin")
    slot = await db_session.get(StudioJobSlotRecord, sweeps.SLOT)
    slot.enabled = False
    await db_session.flush()
    row = await event(db_session, user)
    assert row.last_run_id is None
    with pytest.raises(Conflict):
        await service.sweep_now(db_session, user, row.id, NOW)


async def test_only_one_sweep_per_event_at_a_time(db_session):
    user = await make_user(db_session, role="admin")
    row = await event(db_session, user)
    with pytest.raises(Conflict):
        await service.sweep_now(db_session, user, row.id, NOW)


async def test_a_sweep_stores_each_match_once_tied_to_its_company(db_session, studio):
    user = await make_user(db_session, role="admin")
    company, deal = await watched_company(db_session, "acme.com")
    row = await event(db_session, user, date_start=date(2026, 11, 20))
    run = await swept(
        db_session,
        studio,
        row,
        taking_part(),
        taking_part(role="speaker"),
        taking_part(edition_year=2025),
        taking_part(domain="stranger.com"),
        taking_part(role="caterer"),
    )
    rows = await found(db_session)
    assert {(item.role, item.edition_year) for item in rows} == {
        ("sponsor", 2026),
        ("speaker", 2026),
        ("sponsor", 2025),
    }
    first = next(item for item in rows if item.role == "sponsor" and item.edition_year == 2026)
    assert (first.company_id, first.deal_id, first.confirmed, first.source_url, first.event_date, first.matched_on) == (
        company,
        deal,
        True,
        "https://tsia.example/sponsors",
        "2026-11-20",
        "domain",
    )
    assert (
        run.status,
        run.counts["new"],
        run.counts["no_company"],
        run.counts["skipped"],
        run.counts["not_found"],
    ) == ("succeeded", 3, 1, 1, 1)

    second = await service.sweep_now(db_session, user, row.id, NOW + timedelta(days=7))
    await swept(db_session, studio, row, taking_part(), now=NOW + timedelta(days=7))
    await db_session.refresh(second)
    assert second.counts["new"] == 0 and len(await found(db_session)) == 3


async def test_a_short_name_matched_by_name_waits_for_a_person(db_session, studio):
    user = await make_user(db_session, role="admin")
    company = await make_account(db_session, name="Clio", domain="clio.com")
    await make_deal(db_session, company, name="Clio - Beacon", stage="cold", stage_entered_at=NOW - timedelta(days=30))
    long_name, _ = await watched_company(db_session, "longername.com")
    row = await event(db_session, user, date_start=date(2026, 11, 20))
    await swept(
        db_session,
        studio,
        row,
        taking_part(domain="clio.com", company="Clio", matched_on="name"),
        taking_part(domain="longername.com", company="Longername", matched_on="name"),
    )
    rows = {item.company_id: item for item in await found(db_session)}
    assert rows[company].confirmed is False and rows[long_name].confirmed is True
    watch = await db_session.scalar(select(IntentWatchRecord).where(IntentWatchRecord.domain == "clio.com"))
    assert watch.trigger_reason is None  # Not until someone says it's really them.

    assert await brief.for_companies(db_session, {company}) == {}
    await service.confirm(db_session, rows[company].id, NOW)
    await db_session.refresh(watch)
    assert watch.trigger_reason == "events"
    assert (await brief.for_companies(db_session, {company}))[company][0]["role"] == "sponsor"


async def test_a_rejected_match_stays_away(db_session, studio):
    user = await make_user(db_session, role="admin")
    await watched_company(db_session, "clio.com")
    row = await event(db_session, user, date_start=date(2026, 11, 20))
    await swept(db_session, studio, row, taking_part(domain="clio.com", company="Clio", matched_on="name"))
    await service.reject(db_session, (await found(db_session))[0].id)
    assert await brief.participants(db_session, row.id) == []
    await service.sweep_now(db_session, user, row.id, NOW + timedelta(days=7))
    await swept(
        db_session,
        studio,
        row,
        taking_part(domain="clio.com", company="Clio", matched_on="name"),
        now=NOW + timedelta(days=7),
    )
    assert await brief.participants(db_session, row.id) == []


async def test_a_new_match_for_an_upcoming_event_is_a_trigger_and_past_editions_arent(db_session, studio):
    user = await make_user(db_session, role="admin")
    await watched_company(db_session, "acme.com")
    await watched_company(db_session, "past.com")
    await watched_company(db_session, "client.com", "closed_won")
    row = await event(db_session, user, date_start=date(2026, 11, 20))
    run = await swept(
        db_session,
        studio,
        row,
        taking_part(),
        taking_part(domain="past.com", edition_year=2025),
        taking_part(domain="client.com"),
    )
    assert run.counts["triggers"] == 2
    watches = {
        watch.domain: watch
        for watch in (
            await db_session.scalars(select(IntentWatchRecord).execution_options(populate_existing=True))
        ).all()
    }
    assert watches["acme.com"].trigger_reason == "events"
    assert watches["past.com"].trigger_reason is None
    assert watches["client.com"].trigger_reason is None  # A client's check is only for a champion moving.
    signal = await db_session.scalar(
        select(IntentSignalRecord).where(IntentSignalRecord.domain == "acme.com", IntentSignalRecord.source == "events")
    )
    assert (signal.type, signal.detail, signal.date, signal.is_trigger) == (
        "sponsor",
        "Sponsor at TSIA World 2026",
        "2026-11-20",
        True,
    )


async def test_a_match_for_an_event_thats_been_and_gone_is_no_trigger(db_session, studio):
    user = await make_user(db_session, role="admin")
    await watched_company(db_session, "acme.com")
    row = await event(db_session, user, date_start=date(2026, 3, 1))
    await swept(db_session, studio, row, taking_part())
    assert (await db_session.scalar(select(IntentWatchRecord))).trigger_reason is None


async def test_intent_checks_are_told_about_events(db_session, studio):
    from gtm.modules.intent import payload

    user = await make_user(db_session, role="admin")
    await watched_company(db_session, "acme.com")
    row = await event(db_session, user, date_start=date(2026, 11, 20), beacon_attending=True, beacon_people=[user])
    await swept(db_session, studio, row, taking_part())
    watch = await db_session.scalar(select(IntentWatchRecord).execution_options(populate_existing=True))
    run = StudioRunRecord(
        job_slot="intent.tracking",
        status="running",
        is_test=False,
        queued_at=NOW,
        counts={},
        skipped=[],
        request={"mode": "event", "watch_ids": [str(watch.id)]},
    )
    item = json.loads((await payload.build(db_session, run, NOW))["data"])["items"][0]
    assert item["events"] == [
        {
            "event": "TSIA World",
            "edition_year": 2026,
            "role": "sponsor",
            "event_date": "2026-11-20",
            "source_url": "https://tsia.example/sponsors",
            "beacon_attending": True,
        }
    ]
    assert item["external_signals"][0]["source"] == "events"


async def settle_seeded_events(session) -> None:
    """The four events the database starts with have no date or website, so the weekly sweep would take them; give them both (a date far out) so a test of the sweep counts only its own events."""
    await session.execute(text("UPDATE events SET website = 'https://seeded.example', date_start = '2099-01-01' WHERE date_start IS NULL"))
    await session.flush()


async def set_weekly(session, on: bool = True) -> None:
    await service.save_settings(session, await make_user(session, role="admin"), on, NOW)


async def test_the_weekly_sweep_is_off_by_default_and_covers_the_next_120_days(db_session):
    user = await make_user(db_session, role="admin")
    await settle_seeded_events(db_session)
    near = await event(db_session, user, "Near", date_start=TODAY + timedelta(days=30))
    await event(db_session, user, "Far", date_start=TODAY + timedelta(days=200), website="https://far.example")
    await event(db_session, user, "Gone", date_start=TODAY - timedelta(days=5), website="https://gone.example")
    for row in (await db_session.scalars(select(StudioRunRecord))).all():
        row.status = "succeeded"
    await db_session.flush()
    later = NOW + timedelta(days=8)
    assert await sweeps.plan_due(db_session, later, allowed=True) == 0  # Starts switched off.
    await set_weekly(db_session)
    assert await sweeps.plan_due(db_session, later, allowed=False) == 0  # Staging doesn't fire schedules.
    assert await sweeps.plan_due(db_session, later, allowed=True) == 1
    await db_session.refresh(near)
    assert near.last_swept_at == later
    assert (
        await sweeps.plan_due(db_session, later + timedelta(minutes=1), allowed=True) == 0
    )  # Already going, and swept this week.
    (await db_session.get(StudioRunRecord, near.last_run_id)).status = "succeeded"
    await db_session.flush()
    assert await sweeps.plan_due(db_session, later + timedelta(days=6), allowed=True) == 0
    assert await sweeps.plan_due(db_session, later + timedelta(days=7), allowed=True) == 1


async def test_a_failed_sweep_says_so_and_keeps_what_it_recovered(db_session, studio):
    user = await make_user(db_session, role="admin")
    await watched_company(db_session, "acme.com")
    row = await event(db_session, user, date_start=date(2026, 11, 20))
    await runs.tick(db_session, studio, NOW)
    run = await db_session.get(StudioRunRecord, row.last_run_id)
    await db_session.refresh(run)
    studio.finish(run.execution_id, result(taking_part()), status="failed", error="AI step timed out")
    await runs.tick(db_session, studio, NOW + timedelta(minutes=5))
    await db_session.refresh(run)
    assert (run.status, run.error, run.counts["partial"]) == ("failed", "AI step timed out", True)
    listed = next(item for item in await service.list_events(db_session) if item.id == row.id)
    assert (listed.last_run_status, listed.last_run_error, listed.sweeping) == ("failed", "AI step timed out", False)


async def test_a_deleted_event_fails_its_queued_sweep_with_a_reason(db_session, studio):
    user = await make_user(db_session, role="admin")
    row = await event(db_session, user)
    run_id = row.last_run_id
    await service.delete(db_session, row.id)
    await runs.tick(db_session, studio, NOW)
    run = await db_session.get(StudioRunRecord, run_id)
    await db_session.refresh(run)
    assert run.status == "failed" and "deleted" in run.error


async def test_event_details_are_checked(db_session):
    user = await make_user(db_session, role="admin")
    with pytest.raises(Unprocessable):
        await event(db_session, user, date_start=date(2026, 11, 20), date_end=date(2026, 11, 19))
    with pytest.raises(Unprocessable):
        await event(db_session, user, beacon_people=[await make_user(db_session, role="ae", is_active=False)])
    await event(db_session, user, "Twice", edition_year=2026)
    with pytest.raises(Conflict):
        await event(db_session, user, "twice", edition_year=2026)


async def test_moving_an_event_starts_its_countdown_again(db_session):
    user = await make_user(db_session, role="admin")
    row = await event(
        db_session, user, date_start=TODAY + timedelta(days=10), beacon_attending=True, beacon_people=[user]
    )
    row.pre_alerts_sent = [14]
    await db_session.flush()
    await service.change(db_session, row.id, EventChange(notes="Booth 12"), NOW)
    await db_session.refresh(row)
    assert (row.pre_alerts_sent, row.notes) == ([14], "Booth 12")
    await service.change(db_session, row.id, EventChange(date_start=date(2027, 2, 1)), NOW)
    await db_session.refresh(row)
    assert (row.pre_alerts_sent, row.edition_year) == ([], 2027)


@pytest.mark.parametrize(
    ("left", "sent", "due"),
    [
        (30, [], None),
        (15, [], None),
        (14, [], 14),
        (9, [], 14),
        (9, [14], None),
        (3, [14], 3),
        (2, [], 3),
        (0, [14], 3),
        (2, [14, 3], None),
        (-1, [], None),
    ],
)
def test_which_alert_is_owed(left, sent, due):
    row = EventRecord(name="x", beacon_attending=True, date_start=TODAY + timedelta(days=left), pre_alerts_sent=sent)
    assert brief.alert_due(row, TODAY) == due


def test_an_event_nobody_is_going_to_is_owed_nothing():
    assert (
        brief.alert_due(EventRecord(name="x", beacon_attending=False, date_start=TODAY, pre_alerts_sent=[]), TODAY)
        is None
    )
    assert (
        brief.alert_due(EventRecord(name="x", beacon_attending=True, date_start=None, pre_alerts_sent=[]), TODAY)
        is None
    )


async def test_the_pre_event_alert_lists_watched_companies_for_the_people_going(db_session, studio):
    user = await make_user(db_session, role="admin")
    going = await make_user(db_session, role="ae")
    await watched_company(db_session, "acme.com")
    await make_account(
        db_session, name="Unwatched", domain="unwatched.com", account_status="not_a_fit"
    )  # every other account is watched (4 Nov)
    row = await event(
        db_session, user, date_start=TODAY + timedelta(days=14), beacon_attending=True, beacon_people=[going]
    )
    await swept(
        db_session,
        studio,
        row,
        taking_part(),
        taking_part(domain="unwatched.com", company="Unwatched"),
        taking_part(edition_year=2024, role="speaker"),
    )
    alerts = await brief.due_alerts(db_session, TODAY)
    assert [(alert.days, alert.recipients, alert.companies) for alert in alerts] == [(14, [going], ["Acme"])]
    brief.mark_sent(alerts[0].event, alerts[0].days)
    await db_session.flush()
    assert await brief.due_alerts(db_session, TODAY) == []
    assert (await brief.due_alerts(db_session, TODAY + timedelta(days=11)))[0].days == 3


async def test_the_alert_waits_for_a_sweep_thats_still_going(db_session, studio):
    user = await make_user(db_session, role="admin")
    going = await make_user(db_session, role="ae")
    await watched_company(db_session, "acme.com")
    row = await event(
        db_session, user, date_start=TODAY + timedelta(days=14), beacon_attending=True, beacon_people=[going]
    )
    assert await brief.due_alerts(db_session, TODAY) == []
    await swept(db_session, studio, row, taking_part())
    assert [alert.companies for alert in await brief.due_alerts(db_session, TODAY)] == [["Acme"]]


async def test_the_classic_task_tells_each_attendee_once(db_session, studio):

    from app.tasks.sourcing import send_pre_event_alerts

    user = await make_user(db_session, role="admin")
    going = await make_user(db_session, role="ae")
    slot = await db_session.get(StudioJobSlotRecord, sweeps.SLOT)
    slot.enabled = False  # No sweep to wait for.
    await event(
        db_session, user, date_start=(await _today()) + timedelta(days=2), beacon_attending=True, beacon_people=[going]
    )
    assert await send_pre_event_alerts(db_session) == 1
    assert await send_pre_event_alerts(db_session) == 0
    rows = (
        await db_session.execute(
            text("select type, title, body from notifications where user_id = :user"), {"user": going}
        )
    ).all()
    assert [(row.type, row.title) for row in rows] == [("event_pre_alert", "TSIA World is in 3 days")]
    assert rows[0].body == "No watched companies found yet."


async def _today() -> date:
    from gtm.platform.types import utc_now_naive

    return utc_now_naive().date()


async def test_participants_show_segment_owner_and_the_people_we_know(db_session, studio):
    owner = await make_user(db_session, role="ae", name="Olu Owner")
    user = await make_user(db_session, role="admin")
    company, _ = await watched_company(db_session, "acme.com", assigned_to_id=owner)
    await make_prospect(
        db_session,
        company,
        first_name="Jane",
        last_name="Doe",
        title="VP Services",
        linkedin_url="https://linkedin.com/in/jane",
    )
    row = await event(db_session, user, date_start=date(2026, 11, 20))
    await swept(db_session, studio, row, taking_part())
    person = (await brief.participants(db_session, row.id))[0]
    assert (person.company_name, person.segment, person.owner.name, person.contacts[0].name) == (
        "Acme",
        "warm",
        "Olu Owner",
        "Jane Doe",
    )


async def test_the_account_panel_shows_whats_coming_before_whats_past(api, db_session, studio):
    user = await make_user(db_session, role="admin")
    company, _ = await watched_company(db_session, "acme.com")
    upcoming = await event(
        db_session, user, "Upcoming", date_start=(await _today()) + timedelta(days=40), location="Austin"
    )
    await swept(
        db_session,
        studio,
        upcoming,
        taking_part(edition_year=upcoming.edition_year),
        taking_part(edition_year=2024, role="speaker"),
    )
    await db_session.commit()
    response = await api.get(f"/api/v2/events/accounts/{company}", headers=bearer(token_for(user, role="admin")))
    assert response.status_code == 200, response.text
    rows = response.json()
    assert [(row["edition_year"], row["upcoming"], row["location"]) for row in rows] == [
        (upcoming.edition_year, True, "Austin"),
        (2024, False, None),
    ]


async def test_anyone_can_read_events_and_only_managers_change_them(api, db_session):
    ae = await make_user(db_session, role="ae")
    admin = await make_user(db_session, role="admin")
    await db_session.commit()
    reader = bearer(token_for(ae, role="ae"))
    # "Create and edit events" (manage_events) is on for marketing and marketing head by default (not for AEs or SDRs); setting up sweeps stays with sourcing setup.
    assert (await api.get("/api/v2/events", headers=reader)).status_code == 200  # everyone signed in can read
    assert (await api.get("/api/v2/events", headers=reader)).json()["can_edit"] is False
    assert (await api.delete(f"/api/v2/events/{uuid.uuid4()}", headers=reader)).status_code == 403
    assert (await api.put("/api/v2/events/settings", json={"weekly_enabled": True}, headers=reader)).status_code == 403
    manager = bearer(token_for(admin, role="admin"))
    created = await api.post(
        "/api/v2/events",
        json={"name": "New Event", "date_start": "2027-03-01", "beacon_people": [str(ae)]},
        headers=manager,
    )
    assert created.status_code == 201, created.text
    row = next(item for item in created.json()["items"] if item["name"] == "New Event")
    assert row["sweeping"] is True and row["beacon_people"][0]["id"] == str(ae)
    assert (await api.post(f"/api/v2/events/{row['id']}/sweep", headers=manager)).status_code == 409
    changed = await api.patch(f"/api/v2/events/{row['id']}", json={"beacon_attending": True}, headers=manager)
    assert next(item for item in changed.json()["items"] if item["id"] == row["id"])["beacon_attending"] is True
    assert (await api.delete(f"/api/v2/events/{row['id']}", headers=manager)).status_code == 204
    assert (await api.put("/api/v2/events/settings", json={"weekly_enabled": True}, headers=manager)).json()[
        "weekly_enabled"
    ] is True
