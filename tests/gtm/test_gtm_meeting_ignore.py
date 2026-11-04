"""A customer's calls and what a rep ignored stay on record and ask nothing of anyone."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select, text

from gtm.modules.alerts import trends
from gtm.modules.dealcycle import meetings as cycle
from gtm.modules.dealcycle.models import MeetingStateRecord
from gtm.modules.deals.models import DealRecord
from gtm.modules.meetings import work
from gtm.modules.meetings.models import MeetingIgnoreRecord
from gtm.platform.clock import local_day
from gtm.modules.plan.first_meetings import _rows as first_meeting_rows
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, insert_row, make_account, make_deal, make_user, token_for


def _series(key, at):
    return f"gcal:{key}_{at:%Y%m%dT%H%M%SZ}"


async def _meeting(session, title, at, **columns):
    if "attendees" not in columns and columns.get("company_id"):  # someone from the account is on its meetings
        domain = await session.scalar(text("SELECT domain FROM companies WHERE id = :id"), {"id": columns["company_id"]})
        columns["attendees"] = [{"email": f"guest@{domain}"}]
    values = {"status": "scheduled", "meeting_type": "discovery", "manually_linked": False, "is_internal": False, "created_at": utc_now_naive(), "scheduled_at": at, **columns}
    return await insert_row(session, "meetings", title=title, **values)


async def _repeat(session, title, key, at, **columns):
    return await _meeting(session, title, at, external_source="google_calendar", external_source_id=_series(key, at), **columns)


async def _list(api, user, **params):
    query = "&".join(f"{k}={v}" for k, v in {"scope": "team", "limit": 100, **params}.items())
    return (await api.get(f"/api/v2/meetings?{query}", headers=bearer(token_for(user, "ae")))).json()


async def _upcoming(api, user, **params):
    return sorted(item["title"] for item in (await _list(api, user, view="upcoming", **params))["items"])


async def _ignore(api, user, meeting, span):
    return await api.post(f"/api/v2/meetings/{meeting}/ignore", json={"span": span}, headers=bearer(token_for(user, "ae")))


async def test_a_customers_calls_leave_the_lists_and_can_still_be_found(api, db_session):
    rep = await make_user(db_session, role="ae")
    customer = await make_account(db_session, name="Customer Co")
    await make_deal(db_session, customer, name="Customer Co - Beacon", stage="closed_won")
    prospect = await make_account(db_session, name="Prospect Co")
    await make_deal(db_session, prospect, name="Prospect Co - Beacon", stage="demo_done")
    tomorrow = utc_now_naive() + timedelta(days=1)
    review = await _meeting(db_session, "Weekly review", tomorrow, company_id=customer, owner_user_id=rep)
    await _meeting(db_session, "Discovery", tomorrow, company_id=prospect, owner_user_id=rep)

    body = await _list(api, rep, view="upcoming")
    assert [item["title"] for item in body["items"]] == ["Discovery"] and body["counts"]["upcoming"] == 1 and body["next"]["title"] == "Discovery"

    hidden = await _list(api, rep, view="upcoming", hidden="only")
    assert [item["title"] for item in hidden["items"]] == ["Weekly review"] and hidden["items"][0]["hidden"]["kind"] == "customer"

    detail = (await api.get(f"/api/v2/meetings/{review}", headers=bearer(token_for(rep, "ae")))).json()
    assert detail["hidden"]["kind"] == "customer"


async def test_whats_before_the_win_is_the_sale_and_stays_on_the_lists_and_in_the_counts(api, db_session):
    rep = await make_user(db_session, role="ae")
    now = utc_now_naive()
    account = await make_account(db_session, name="Customer Co", assigned_to_id=rep)
    await make_deal(db_session, account, name="Customer Co - Beacon", stage="closed_won", stage_entered_at=now - timedelta(days=5))
    since, until = now - timedelta(days=30), now + timedelta(days=1)
    await _meeting(db_session, "Discovery", now - timedelta(days=20), company_id=account, status="completed", owner_user_id=rep)
    await _repeat(db_session, "POC working session", "poc", now - timedelta(days=10), company_id=account, status="completed", owner_user_id=rep)
    await _repeat(db_session, "Daily standup", "daily", now - timedelta(days=2), company_id=account, status="completed", owner_user_id=rep)

    past = (await _list(api, rep, view="past"))["items"]
    assert sorted(item["title"] for item in past) == ["Discovery", "POC working session"]
    assert [item["title"] for item in (await _list(api, rep, view="past", hidden="only"))["items"]] == ["Daily standup"]
    assert sorted(row.title for row in await first_meeting_rows(db_session, since, until)) == ["Discovery", "POC working session"]


async def test_a_one_off_on_an_upsell_since_lost_was_a_sale_and_stays_counted(api, db_session):
    rep = await make_user(db_session, role="ae")
    now = utc_now_naive()
    account = await make_account(db_session, name="Customer Co", assigned_to_id=rep)
    won = await make_deal(db_session, account, name="Customer Co - Beacon", stage="closed_won", stage_entered_at=now - timedelta(days=200))
    lost = await make_deal(db_session, account, name="Customer Co - Upsell", stage="closed_lost")
    parked = await make_deal(db_session, account, name="Customer Co - Second upsell", stage="on_hold")
    since, until = now - timedelta(days=60), now
    held = {"company_id": account, "status": "completed", "owner_user_id": rep}
    await _meeting(db_session, "Upsell workshop", now - timedelta(days=30), deal_id=lost, **held)
    await _meeting(db_session, "Second upsell POC", now - timedelta(days=20), deal_id=parked, **held)
    await _meeting(db_session, "Kickoff", now - timedelta(days=12), deal_id=won, **held)
    await _meeting(db_session, "Support catch up", now - timedelta(days=10), **held)
    await _repeat(db_session, "Weekly status", "weekly", now - timedelta(days=5), deal_id=lost, **held)

    assert sorted(item["title"] for item in (await _list(api, rep, view="past"))["items"]) == ["Second upsell POC", "Upsell workshop"]
    assert sorted(item["title"] for item in (await _list(api, rep, view="past", hidden="only"))["items"]) == ["Kickoff", "Support catch up", "Weekly status"]
    assert sorted(row.title for row in await first_meeting_rows(db_session, since, until)) == ["Second upsell POC", "Upsell workshop"]


async def test_ignoring_a_series_leaves_earlier_repeats_someone_logged_as_held(api, db_session):
    rep = await make_user(db_session, role="ae")
    now = utc_now_naive()
    account = await make_account(db_session, name="Live Co", assigned_to_id=rep)
    since, until = now - timedelta(days=30), now + timedelta(days=30)
    await _repeat(db_session, "Weekly sync", "weekly", now - timedelta(days=14), company_id=account, status="completed", owner_user_id=rep)
    never_logged = await _repeat(db_session, "Weekly sync", "weekly", now - timedelta(days=7), company_id=account, owner_user_id=rep)
    coming = await _repeat(db_session, "Weekly sync", "weekly", now + timedelta(days=7), company_id=account, owner_user_id=rep)

    response = await _ignore(api, rep, coming, "forever")
    assert response.json()["just_this_one"] is False

    assert [row.title for row in await first_meeting_rows(db_session, since, until)] == ["Weekly sync"]
    assert (await _list(api, rep, view="past"))["counts"]["needs_outcome"] == 0
    assert (await _list(api, rep, view="past", hidden="only"))["items"][0]["id"] == str(never_logged)


async def test_a_repeat_beside_an_open_deal_is_delivery_unless_its_title_says_its_selling(api, db_session):
    rep = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Both Co")
    await make_deal(db_session, account, name="Both Co - first product", stage="closed_won")
    await make_deal(db_session, account, name="Both Co - second product", stage="qualified_lead")
    tomorrow = utc_now_naive() + timedelta(days=1)
    await _repeat(db_session, "Daily standup", "standup", tomorrow, company_id=account)
    await _repeat(db_session, "Pricing review", "pricing", tomorrow, company_id=account)
    await _meeting(db_session, "One-off catch up", tomorrow, company_id=account)

    assert await _upcoming(api, rep) == ["One-off catch up", "Pricing review"]


async def test_ignoring_a_series_for_a_while_lets_later_ones_come_back_and_can_be_undone(api, db_session):
    rep, other = await make_user(db_session, role="ae", name="Pat Doe"), await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Live Co")
    await make_deal(db_session, account, name="Live Co - Beacon", stage="poc_wip")
    now = utc_now_naive()
    first = await _repeat(db_session, "POC standup", "poc", now + timedelta(days=1), company_id=account, owner_user_id=rep)
    await _repeat(db_session, "POC standup", "poc", now + timedelta(days=8), company_id=account, owner_user_id=rep)
    await _repeat(db_session, "POC standup", "poc", now + timedelta(days=40), company_id=account, owner_user_id=rep)
    assert await _upcoming(api, rep) == ["POC standup"] * 3

    response = await _ignore(api, rep, first, "days_30")
    assert response.status_code == 200
    assert response.json()["kind"] == "ignored" and response.json()["by"]["name"] == "Pat Doe" and response.json()["until"] is not None

    # For everyone on it, not only the person who clicked.
    assert await _upcoming(api, other) == ["POC standup"]
    left = (await _list(api, other, view="upcoming"))["items"][0]
    assert left["scheduled_at"].startswith(f"{now + timedelta(days=40):%Y-%m-%d}")
    assert len((await _list(api, other, view="upcoming", hidden="only"))["items"]) == 2

    assert (await api.delete(f"/api/v2/meetings/{first}/ignore", headers=bearer(token_for(other, "ae")))).status_code == 204
    assert await _upcoming(api, rep) == ["POC standup"] * 3
    kept = (await db_session.scalars(select(MeetingIgnoreRecord))).one()
    assert kept.ended_at is not None and kept.ended_by_id == other and kept.created_by_id == rep


async def test_just_this_one_leaves_the_rest_and_forever_covers_every_repeat(api, db_session):
    rep = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Live Co")
    now = utc_now_naive()
    one = await _repeat(db_session, "Working session", "work", now + timedelta(days=1), company_id=account)
    await _repeat(db_session, "Working session", "work", now + timedelta(days=2), company_id=account)
    await _repeat(db_session, "Working session", "work", now + timedelta(days=400), company_id=account)

    assert (await _ignore(api, rep, one, "one")).json()["just_this_one"] is True
    assert await _upcoming(api, rep) == ["Working session"] * 2

    assert (await _ignore(api, rep, one, "forever")).json()["until"] is None
    assert await _upcoming(api, rep) == []
    # Choosing again replaces what was there.
    assert len((await db_session.scalars(select(MeetingIgnoreRecord).where(MeetingIgnoreRecord.ended_at.is_(None)))).all()) == 1


async def test_a_meeting_further_off_than_the_span_is_still_covered(api, db_session):
    rep = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Live Co")
    now = utc_now_naive()
    far = await _repeat(db_session, "Quarterly", "quarterly", now + timedelta(days=45), company_id=account)
    await _repeat(db_session, "Quarterly", "quarterly", now + timedelta(days=135), company_id=account)

    assert (await _ignore(api, rep, far, "days_30")).status_code == 200

    items = (await _list(api, rep, view="upcoming"))["items"]
    assert [item["scheduled_at"][:10] for item in items] == [f"{now + timedelta(days=135):%Y-%m-%d}"]


async def test_a_copy_with_no_series_goes_by_title_and_account_and_with_no_account_by_calendar(api, db_session):
    rep, other = await make_user(db_session, role="ae", email="rep@beacon.test"), await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Live Co")
    elsewhere = await make_account(db_session, name="Other Co")
    tomorrow = utc_now_naive() + timedelta(days=1)
    await _meeting(db_session, " status call ", tomorrow, company_id=account, external_source="tldv", external_source_id="tldv:1")
    ignored = await _repeat(db_session, "Status call", "status", tomorrow, company_id=account)
    await _meeting(db_session, "Status call", tomorrow, company_id=elsewhere)
    assert (await _ignore(api, rep, ignored, "forever")).status_code == 200
    assert await _upcoming(api, rep) == ["Status call"]

    mine = await _repeat(db_session, "Daily syncup", "syncup", tomorrow, owner_user_id=rep)
    await _meeting(db_session, "Daily syncup", tomorrow, owner_user_id=other, attendees=[{"email": "rep@beacon.test"}])  # someone else's, the rep invited
    assert (await _ignore(api, rep, mine, "forever")).status_code == 200
    assert await _upcoming(api, rep) == ["Daily syncup", "Status call"]


async def test_my_day_doesnt_list_or_ask_about_them(api, db_session):
    rep = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Live Co")
    day = local_day("UTC")
    later = day.now + (day.end - day.now) / 2
    ended = day.start - timedelta(hours=1)
    coming = await _repeat(db_session, "Standup", "standup", later, company_id=account, owner_user_id=rep)
    await _repeat(db_session, "Standup", "standup", ended, company_id=account, owner_user_id=rep)
    await _meeting(db_session, "Demo", later, company_id=account, owner_user_id=rep)

    def titles(body, key):
        return sorted(item["title"] for item in body[key])

    body = (await api.get("/api/v2/my-day?tz=UTC", headers=bearer(token_for(rep, "ae")))).json()
    assert titles(body, "meetings") == ["Demo", "Standup"] and titles(body, "to_close") == ["Standup"]

    assert (await _ignore(api, rep, coming, "days_60")).status_code == 200

    body = (await api.get("/api/v2/my-day?tz=UTC", headers=bearer(token_for(rep, "ae")))).json()
    assert titles(body, "meetings") == ["Demo"] and titles(body, "to_close") == []


async def test_the_deal_cycle_neither_follows_them_nor_makes_a_deal_from_them(api, db_session):
    rep = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Unsold Co", assigned_to_id=rep)
    now = utc_now_naive()
    first = await _repeat(db_session, "Partner sync", "partner", now + timedelta(days=1), company_id=account, owner_user_id=rep)
    assert (await _ignore(api, rep, first, "forever")).status_code == 200

    assert await cycle.scan_booked(db_session, now) == 0

    assert (await db_session.scalars(select(MeetingStateRecord))).all() == []
    assert (await db_session.scalars(select(DealRecord).where(DealRecord.company_id == account))).all() == []


async def test_they_dont_count_as_first_meetings_or_client_meetings(api, db_session):
    rep = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Live Co", assigned_to_id=rep)
    now = utc_now_naive()
    held = now - timedelta(days=2)
    await _meeting(db_session, "Discovery", held, company_id=account, status="completed", owner_user_id=rep)
    weekly = await _repeat(db_session, "Weekly sync", "weekly", held, company_id=account, status="completed", owner_user_id=rep)
    since, until = now - timedelta(days=7), now

    assert len(await first_meeting_rows(db_session, since, until)) == 2
    assert (await trends.counts(db_session, since, until))["meetings"] == 2

    assert (await _ignore(api, rep, weekly, "forever")).status_code == 200

    assert [row.title for row in await first_meeting_rows(db_session, since, until)] == ["Discovery"]
    assert (await trends.counts(db_session, since, until))["meetings"] == 1


async def test_a_calendar_event_saved_as_an_ignored_meeting_is_found_for_the_reminder(api, db_session):
    rep = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Live Co")
    tomorrow = utc_now_naive() + timedelta(days=1)
    ignored = await _repeat(db_session, "Weekly sync", "weekly", tomorrow, company_id=account)
    await _repeat(db_session, "Demo", "demo", tomorrow, company_id=account)
    assert (await _ignore(api, rep, ignored, "forever")).status_code == 200

    found = await work.hidden_source_ids(db_session, [_series("weekly", tomorrow), _series("demo", tomorrow), "gcal:never-saved"])

    assert found == {_series("weekly", tomorrow)}


async def test_ignoring_a_meeting_that_doesnt_exist_is_a_not_found(api, db_session):
    rep = await make_user(db_session, role="ae")
    missing = "00000000-0000-0000-0000-000000000001"
    assert (await _ignore(api, rep, missing, "one")).status_code == 404
    assert (await api.delete(f"/api/v2/meetings/{missing}/ignore", headers=bearer(token_for(rep, "ae")))).status_code == 404
