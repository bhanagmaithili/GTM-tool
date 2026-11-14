"""What 2 Nov's first real sends showed (spec 40): an old Watchtower stops getting work and its mistakes go again, emails go inside the person's hours and each day's cap, and a rep on an old version updates before sending."""
from __future__ import annotations

import uuid
from collections import Counter
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import select, text

from gtm.modules.linkedin_send import queue, typed, versions, views
from gtm.modules.linkedin_send import settings as send_settings
from gtm.modules.linkedin_send.models import LinkedInSendItemRecord
from gtm.modules.linkedin_send.schemas import SendLimits
from gtm.modules.outreach import actions, capacity, delivery, page, placing, sender
from gtm.modules.outreach.models import OutreachDraftRecord, OutreachInboxRecord, SendAttemptRecord
from gtm.modules.outreach.schemas import BulkApprove
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord
from gtm.platform.errors import Unprocessable
from tests.gtm.test_gtm_linkedin_send import WORKING, _approved, _item
from tests.gtm.test_gtm_outreach import company_for, email_step, enrolled, person, rep_actor, sequence_with, written

_q = LinkedInSendItemRecord
OLD, FIXED = "watchtower/0.3.0", "watchtower/0.3.3"
DUE = datetime(2026, 11, 3, 0, 0)


@pytest.fixture(autouse=True)
def reachable(monkeypatch):
    monkeypatch.setattr(queue, "may_reach", lambda address: True)
    monkeypatch.setattr(typed, "may_reach", lambda address: True)
    monkeypatch.setattr(sender, "may_reach", lambda address: True)


async def _on_version(session, rep, client: str | None) -> None:
    (await send_settings.rep_of(session, rep.user_id)).last_client = client
    await session.flush()


async def _item_handed_over(session, rep, name: str = "Dana"):
    draft = await _approved(session, rep, name)
    await queue.next_items(session, rep.user_id, 10, WORKING)
    return draft, await _item(session, draft.id)


# The minimum version


@pytest.mark.parametrize(("client", "goes"), [("watchtower/0.3.0", False), ("watchtower/0.3.2", False), ("watchtower/0.3.3", True), ("watchtower/0.3.10", True), ("watchtower/1.0.0", True), ("extension", False), (None, False)])
def test_who_may_send(client, goes):
    assert versions.may_send(client, "0.3.3") is goes


async def test_an_old_watchtower_gets_nothing_and_the_rep_is_told(db_session):
    rep = await rep_actor(db_session)
    draft = await _approved(db_session, rep)
    assert await queue.next_items(db_session, rep.user_id, 10, WORKING, client=OLD) == []
    assert (await _item(db_session, draft.id)).status == "approved"
    mine = await views.for_me(db_session, rep.user_id, WORKING)
    assert (mine.update_required, mine.min_version, mine.version, mine.open_linkedin) == (True, "0.3.3", "0.3.0", False)
    assert mine.download_url is None  # No link is built in: an admin sets it (spec 42.5).
    config = await views.config_for(db_session, rep.user_id, None, OLD, WORKING)
    assert (config.min_version, config.update_required) == ("0.3.3", True)
    # Updated, the same step goes, and the notice goes away.
    assert len(await queue.next_items(db_session, rep.user_id, 10, WORKING, client=FIXED)) == 1
    assert (await views.for_me(db_session, rep.user_id, WORKING)).update_required is False
    assert (await views.config_for(db_session, rep.user_id, None, FIXED, WORKING)).update_required is False


async def test_with_no_header_the_version_it_last_checked_in_with_counts(db_session):
    rep = await rep_actor(db_session)
    await _approved(db_session, rep)
    await _on_version(db_session, rep, OLD)
    assert await queue.next_items(db_session, rep.user_id, 10, WORKING) == []
    await _on_version(db_session, rep, FIXED)
    assert len(await queue.next_items(db_session, rep.user_id, 10, WORKING)) == 1


async def test_an_admin_can_raise_the_minimum(db_session):
    rep = await rep_actor(db_session)
    await _approved(db_session, rep)
    row = await send_settings.row_of(db_session)
    row.settings = {**(row.settings or {}), "min_version": "0.3.4"}
    await db_session.flush()
    assert await queue.next_items(db_session, rep.user_id, 10, WORKING, client=FIXED) == []
    assert (await views.for_me(db_session, rep.user_id, WORKING)).min_version == "0.3.4"


@pytest.mark.parametrize("link", ["https://drive.google.com/file/d/abc-1_x/view?usp=sharing", "https://drive.google.com/open?id=abc-1_x", "https://drive.google.com/uc?id=abc-1_x&export=download", "https://docs.google.com/file/d/abc-1_x/edit"])
def test_any_form_of_drive_link_gives_the_file(link):
    assert send_settings.drive_file_id(link) == "abc-1_x"
    saved = send_settings.checked(SendLimits(enabled=True, daily_connect_cap=15, weekly_connect_cap=70, daily_message_cap=30, min_delay_s=45, max_delay_s=120, hours_start="08:00", hours_end="18:00", pending_invite_cap=400, download_link=link).model_dump())
    assert saved["download_link"] == "https://drive.google.com/file/d/abc-1_x/view"


@pytest.mark.parametrize("link", ["https://dropbox.com/s/abc/watchtower.zip", "https://drive.google.com.evil.example/file/d/abc/view", "not a link", "https://drive.google.com/drive/folders/abc"])
def test_anything_else_is_refused(link):
    with pytest.raises(Unprocessable, match="Google Drive file link"):
        send_settings.checked(SendLimits(enabled=True, daily_connect_cap=15, weekly_connect_cap=70, daily_message_cap=30, min_delay_s=45, max_delay_s=120, hours_start="08:00", hours_end="18:00", pending_invite_cap=400, download_link=link).model_dump())


# What an old Watchtower says


async def test_not_connected_from_an_old_watchtower_goes_again_and_isnt_held_against_the_rep(db_session):
    rep = await rep_actor(db_session)
    draft, item = await _item_handed_over(db_session, rep)
    await queue.acknowledge(db_session, rep.user_id, item.id, "not_connected", "no Connect button (Follow-only or connections hidden)", None, None, WORKING, client=OLD)
    await db_session.refresh(item)
    await db_session.refresh(draft)
    run = await db_session.get(RunRecord, draft.run_id)
    assert item.status == "approved" and item.not_before is not None and draft.status == "approved" and run.status != "skipped"
    assert (await send_settings.rep_of(db_session, rep.user_id)).failures_in_row == 0
    attempt = await db_session.scalar(select(SendAttemptRecord).where(SendAttemptRecord.queue_item_id == item.id))
    assert (attempt.result, attempt.client, attempt.step_id, attempt.attempt_no) == ("not_connected", OLD, draft.id, 1)


async def test_the_same_answer_from_a_fixed_watchtower_is_believed(db_session):
    rep = await rep_actor(db_session)
    draft, item = await _item_handed_over(db_session, rep)
    await queue.acknowledge(db_session, rep.user_id, item.id, "not_connected", "no Connect button (Follow-only or connections hidden)", None, None, WORKING, client=FIXED)
    await db_session.refresh(item)
    await db_session.refresh(draft)
    assert (item.status, draft.status, draft.delivery_state, draft.reason_code) == ("not_connected", "approved", "needs_you", "no_connect")


async def test_an_old_watchtowers_failures_arent_counted_but_a_fixed_ones_are_and_neither_pauses(db_session):
    rep = await rep_actor(db_session)
    for number in range(3):
        _, item = await _item_handed_over(db_session, rep, f"Old{number}")
        await queue.acknowledge(db_session, rep.user_id, item.id, "failed", "Send button not found in the invite dialog", None, None, WORKING, client=OLD)
    held = await send_settings.rep_of(db_session, rep.user_id)
    assert held.failures_in_row == 0 and held.paused_until is None
    for number in range(3):
        _, item = await _item_handed_over(db_session, rep, f"New{number}")
        await queue.acknowledge(db_session, rep.user_id, item.id, "failed", "Page didn't load", None, None, WORKING, client=FIXED)
    fixed = await send_settings.rep_of(db_session, rep.user_id)
    assert fixed.failures_in_row == 3 and fixed.paused_until is None  # counted as information, never a pause


# A rep on an old version sends nothing until they update


async def _email_ready(session, rep, name: str = "Dana"):
    company = await company_for(session, rep, name=f"Acme{uuid.uuid4().hex[:4]}")
    contact = await person(session, rep, company, name, timezone="America/New_York")
    await enrolled(session, rep, await sequence_with(session, rep, [email_step()], name=f"C{uuid.uuid4().hex[:6]}"), contact)
    draft = await written(session, contact, "Hello there", "Hi")
    draft.opened_at = WORKING
    await session.flush()
    return draft


async def test_on_an_old_version_nothing_can_be_approved_or_sent(db_session):
    rep = await rep_actor(db_session)
    draft = await _email_ready(db_session, rep)
    await _on_version(db_session, rep, OLD)
    with pytest.raises(Unprocessable, match=r"Update Watchtower to 0\.3\.3"):
        await actions.approve(db_session, rep, draft.id, WORKING)
    with pytest.raises(Unprocessable, match=r"Update Watchtower to 0\.3\.3"):
        await actions.bulk_approve(db_session, rep, BulkApprove(ids=[draft.id]), WORKING)
    with pytest.raises(Unprocessable, match=r"Update Watchtower to 0\.3\.3"):
        await actions.send_manually(db_session, rep, draft.id, WORKING)
    with pytest.raises(Unprocessable, match=r"Update Watchtower to 0\.3\.3"):
        await typed.send(db_session, rep.user_id, draft.contact_id, "connect", "Hi Dana", WORKING)
    assert draft.status == "draft"
    await _on_version(db_session, rep, FIXED)
    await actions.approve(db_session, rep, draft.id, WORKING)


@pytest.mark.parametrize("how", ["never_connected", "rep_off", "kill_switch"])
async def test_nobody_else_is_stopped(db_session, how):
    rep = await rep_actor(db_session)
    draft = await _email_ready(db_session, rep)
    row = await send_settings.rep_of(db_session, rep.user_id)
    row.last_client = OLD
    if how == "never_connected":
        row.last_poll_at, row.last_client = None, None
    elif how == "rep_off":
        row.enabled = False
    else:
        limits = await send_settings.row_of(db_session)
        limits.settings = {**(limits.settings or {}), "enabled": False}
    await db_session.flush()
    await actions.approve(db_session, rep, draft.id, WORKING)
    assert (await views.for_me(db_session, rep.user_id, WORKING)).update_required is False


# Who's where


async def _cap(session, rep, cap: int):
    inbox = await session.scalar(select(OutreachInboxRecord).where(OutreachInboxRecord.user_id == rep.user_id))
    inbox.daily_cap = cap
    await session.flush()
    return inbox


async def _approved_email(session, rep, name: str, **fields) -> OutreachDraftRecord:
    company = await company_for(session, rep, name=f"Acme{uuid.uuid4().hex[:4]}")
    contact = await person(session, rep, company, name, **fields)
    await enrolled(session, rep, await sequence_with(session, rep, [email_step()], name=f"C{uuid.uuid4().hex[:6]}"), contact)
    draft = await written(session, contact, "Hello there", "Hi")
    # Enrolling makes the step due on the real clock, and nothing goes before it's due. Pin it to the tests' day, before any
    # time they plan at, or what goes when depends on the hour the suite runs.
    (await session.get(RunRecord, draft.run_id)).due_at = DUE
    await actions.approve(session, rep, draft.id, WORKING)
    return draft


def _local(draft, zone: str) -> datetime:
    return draft.scheduled_for.replace(tzinfo=ZoneInfo("UTC")).astimezone(ZoneInfo(zone))


async def _workspace(session, zone: str) -> None:
    await session.execute(text("UPDATE workspace_settings SET analytics_settings = jsonb_set(COALESCE(analytics_settings, '{}')::jsonb, '{workspace_timezone}', to_jsonb(CAST(:zone AS text)))"), {"zone": zone})


@pytest.mark.parametrize(("location", "zone"), [("Dallas-Fort Worth, United States", "America/Chicago"), ("New York, NY, United States", "America/New_York"), ("Santa Clara, California, United States", "America/Los_Angeles"), ("Brighton and Hove, England, United Kingdom", "Europe/London"), ("United States", "America/New_York")])
def test_where_someone_is_gives_their_zone(location, zone):
    contact = ProspectRecord(first_name="Dana", timezone=None, phone=None, enrichment_data={"prospecting": {"location": location}})
    assert capacity.timezone_for(contact, None) == zone


async def test_the_go_live_mix_goes_in_each_persons_hours_and_inside_each_days_cap(db_session):
    """Jacob's 30, in the shape production had: most with no zone but a location, a week-1 cap of 15."""
    await _workspace(db_session, "UTC")
    rep = await rep_actor(db_session, inboxes=1)
    places = {"New York, NY, United States": "America/New_York", "Dallas-Fort Worth, United States": "America/Chicago", "San Francisco, CA, United States": "America/Los_Angeles", "Denver, CO, United States": "America/Denver", "Brighton and Hove, England, United Kingdom": "Europe/London"}
    drafts = []
    for number in range(30):
        location = list(places)[number % len(places)]
        drafts.append((await _approved_email(db_session, rep, f"P{number}", enrichment_data={"prospecting": {"location": location}}, timezone=None), places[location]))
    await _cap(db_session, rep, 15)
    await sender.plan(db_session, WORKING)
    await db_session.flush()
    days: Counter = Counter()
    for draft, zone in drafts:
        await db_session.refresh(draft)
        assert draft.scheduled_for is not None
        local = _local(draft, zone)
        assert local.weekday() < 5 and (8, 0) <= (local.hour, local.minute) and (local.hour, local.minute) < (17, 30), f"{zone} {local}"
        days[draft.scheduled_for.date()] += 1
        enrollment = await db_session.get(EnrollmentRecord, draft.enrollment_id)
        assert enrollment.timezone == zone
    assert max(days.values()) <= 15 and sum(days.values()) == 30 and len(days) >= 2
    # What can't go today says so, with the day it goes, and can still go by hand.
    waiting = [draft for draft, _ in drafts if draft.status == "approved"]
    assert waiting and all(draft.capacity_wait and draft.send_note == placing.FULL for draft in waiting)
    assert sum(1 for draft, _ in drafts if draft.status == "scheduled" and draft.scheduled_for.date() == WORKING.date()) == 15


async def test_nothing_to_go_on_stays_on_the_workspaces_zone(db_session):
    await _workspace(db_session, "America/Chicago")
    rep = await rep_actor(db_session, inboxes=1)
    draft = await _approved_email(db_session, rep, "Nowhere", timezone=None)
    await sender.plan(db_session, datetime(2026, 11, 3, 6, 0))
    await db_session.flush()
    await db_session.refresh(draft)
    assert (await db_session.get(EnrollmentRecord, draft.enrollment_id)).timezone is None
    assert _local(draft, "America/Chicago").hour == 8


async def test_an_email_already_placed_in_their_night_moves_by_itself(db_session):
    """What the old planner left: 08:00 UTC is 3 am on the East Coast."""
    await _workspace(db_session, "UTC")
    rep = await rep_actor(db_session, inboxes=1)
    draft = await _approved_email(db_session, rep, "Night", timezone=None, enrichment_data={"prospecting": {"location": "New York, NY, United States"}})
    await sender.plan(db_session, datetime(2026, 11, 3, 0, 30))
    await db_session.flush()
    draft.scheduled_for, draft.status = datetime(2026, 11, 3, 8, 0), "scheduled"
    (await db_session.get(EnrollmentRecord, draft.enrollment_id)).timezone = None
    await db_session.flush()
    await sender.plan(db_session, datetime(2026, 11, 3, 0, 31))
    await db_session.flush()
    await db_session.refresh(draft)
    local = _local(draft, "America/New_York")
    assert draft.status == "scheduled" and (local.hour, local.minute) == (8, 0)


async def test_a_good_time_stays_put_and_new_ones_fit_around_it(db_session):
    await _workspace(db_session, "UTC")
    rep = await rep_actor(db_session, inboxes=1)
    pacific = await _approved_email(db_session, rep, "Pacific", timezone="America/Los_Angeles")
    at = datetime(2026, 11, 3, 6, 0)
    await sender.plan(db_session, at)
    await db_session.flush()
    await db_session.refresh(pacific)
    first = pacific.scheduled_for
    # Someone further east can go hours before it, rather than queueing behind it.
    eastern = await _approved_email(db_session, rep, "Eastern", timezone="America/New_York")
    await sender.plan(db_session, at + timedelta(minutes=1))
    await db_session.flush()
    await db_session.refresh(pacific)
    await db_session.refresh(eastern)
    assert pacific.scheduled_for == first and _local(eastern, "America/New_York").hour == 8 and eastern.scheduled_for < first


async def test_review_and_send_lists_what_goes_next_first(db_session):
    await _workspace(db_session, "UTC")
    rep = await rep_actor(db_session, inboxes=1)
    pacific = await _approved_email(db_session, rep, "Pacific", timezone="America/Los_Angeles")
    eastern = await _approved_email(db_session, rep, "Eastern", timezone="America/New_York")
    london = await _approved_email(db_session, rep, "London", timezone="Europe/London")
    at = datetime(2026, 11, 3, 6, 0)
    await sender.plan(db_session, at)
    await db_session.flush()
    built = await page.build(db_session, rep, None, "UTC", at)
    assert [card.id for card in built.approved] == [london.id, eastern.id, pacific.id]


@pytest.mark.parametrize(
    ("detail", "code"),
    [
        ("LinkedIn asks for their email to connect", "email_required"),
        ("note is 312 characters; LinkedIn allows 300", "note_too_long"),  # 0.3.4
        ("note too long: 312 characters; LinkedIn allows 300", "note_too_long"),  # 0.3.5
        ("LinkedIn won't allow a note on this account right now", "note_limit"),  # 0.3.4
        ("note limit reached: LinkedIn won't allow a note on this account right now", "note_limit"),  # 0.3.5
        ("Something new", "blocked"),
    ],
)
def test_both_watchtower_versions_blocked_wordings_read_the_same(detail, code):
    assert delivery.linkedin_reason("blocked", detail, "connect")[0] == code
