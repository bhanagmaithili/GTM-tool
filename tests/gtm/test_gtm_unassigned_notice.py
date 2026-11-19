"""The daily approver notice for marketing leads with no SDR: off by default, counts only leads past the pickup window, once a day, in-app only."""
from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

from sqlalchemy import text

from gtm.modules.intake import unassigned_notice as notice
from gtm.modules.intake.hours import Schedule, add_working_hours
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import make_account, make_user

ON = SimpleNamespace(unassigned_notice_on=True)
OFF = SimpleNamespace(unassigned_notice_on=False)
MONDAY_NOON_UTC = datetime(2026, 11, 16, 12, 0)  # 17:30 in Kolkata, Monday


async def _routing(db_session, approvers, members=()):
    from gtm.modules.intake.routing import DEFAULT_HOURS, RoutingRecord

    db_session.add(RoutingRecord(id=1, approver_ids=list(approvers), members=list(members), default_hours=dict(DEFAULT_HOURS), us_countries=["United States"], pickup_hours=4,
                                 escalate_hours=1, pickup_rule_on=False, last_pick={}))  # fmt: skip
    await db_session.flush()



async def _approver(db_session, *, name="Annie Approver") -> object:
    annie = await make_user(db_session, role="admin", name=name)
    await _routing(db_session, [annie])
    return annie


async def _bells(db_session):
    return (await db_session.execute(text("SELECT user_id, type, title, body, dedup_key FROM notifications"))).all()


def test_the_title_counts_in_plain_words():
    assert notice._title(1) == "1 marketing lead has no SDR yet"
    assert notice._title(29) == "29 marketing leads have no SDR yet"


def test_the_body_names_the_leads_and_caps_the_list():
    n = notice.build([f"Lead {i:02d}" for i in range(12)], "2026-11-16", (), "https://crm.example/")
    assert n.count == 12 and "Lead 00" in n.body and "Lead 09" in n.body and "Lead 10" not in n.body and "and 2 more" in n.body
    # Opens the marketing leads list (Accounts, Marketing source) on the leads with no AE and no SDR, not the analytics dashboard.
    assert n.url == "https://crm.example/accounts?origin=marketing&mine=0&ae=__unassigned__&sdr=__unassigned__"


async def test_it_does_nothing_while_the_switch_is_off(db_session):
    await _approver(db_session)
    await make_account(db_session, name="Loose", lead_origin="marketing", marketing_added_at=utc_now_naive() - timedelta(days=2))

    assert (await notice.plan(db_session, cfg=OFF)).status == "off"
    assert (await notice.notify(db_session, cfg=OFF)).created == 0
    assert (await notice.notify(db_session)).status == "off"  # no automation row at all
    assert await _bells(db_session) == []


async def test_only_leads_past_the_window_with_nobody_on_them_are_counted(db_session):
    annie = await _approver(db_session)
    rep = await make_user(db_session, role="sdr")
    now = MONDAY_NOON_UTC
    old = now - timedelta(days=3)
    await make_account(db_session, name="Zed Loose", lead_origin="marketing", marketing_added_at=old)
    await make_account(db_session, name="Amy Loose", lead_origin="marketing", marketing_added_at=old)
    await make_account(db_session, name="Has SDR", lead_origin="marketing", marketing_added_at=old, sdr_id=rep)
    await make_account(db_session, name="Has owner", lead_origin="marketing", marketing_added_at=old, assigned_to_id=rep)
    await make_account(db_session, name="Fresh", lead_origin="marketing", marketing_added_at=now - timedelta(hours=1))  # inside the window
    await make_account(db_session, name="Sales only")

    result = await notice.plan(db_session, now, ON)

    assert result.status == "sent" and result.notice is not None
    assert result.notice.names == ("Amy Loose", "Zed Loose") and result.notice.title == "2 marketing leads have no SDR yet"
    assert result.notice.recipients == (annie,)


async def test_the_notice_says_how_many_have_no_sdr_in_all_so_it_matches_the_list_it_links_to(db_session):
    await _approver(db_session)
    now = MONDAY_NOON_UTC
    await make_account(db_session, name="Old Loose", lead_origin="marketing", marketing_added_at=now - timedelta(days=3))
    await make_account(db_session, name="Fresh Loose", lead_origin="marketing", marketing_added_at=now - timedelta(hours=1))  # inside the window: not counted in the title, but on the list

    notice_ = (await notice.plan(db_session, now, ON)).notice

    assert notice_ is not None and notice_.count == 1 and notice_.total == 2
    assert "2 marketing leads have no SDR in all" in notice_.body and "marketing leads list" in notice_.body


async def test_the_window_runs_on_working_hours_only(db_session):
    await _approver(db_session)
    friday_evening = datetime(2026, 11, 13, 12, 30)  # 18:00 in Kolkata: the shift just ended
    await make_account(db_session, name="Weekend lead", lead_origin="marketing", marketing_added_at=friday_evening)
    saturday = datetime(2026, 11, 14, 12, 0)
    sunday = datetime(2026, 11, 15, 12, 0)
    monday_early = datetime(2026, 11, 16, 6, 0)  # 11:30 in Kolkata: 2.5 working hours in
    monday_later = datetime(2026, 11, 16, 9, 30)  # 15:00 in Kolkata: past 4 working hours

    assert add_working_hours(friday_evening, 4, Schedule()) > monday_early
    for early in (saturday, sunday, monday_early):
        assert (await notice.plan(db_session, early, ON)).status == "none"
    assert (await notice.plan(db_session, monday_later, ON)).notice.count == 1


async def test_a_lead_that_was_touched_is_not_counted(db_session):
    await _approver(db_session)
    from tests.gtm.factories import add_activity, make_prospect

    now = MONDAY_NOON_UTC
    account = await make_account(db_session, name="Touched", lead_origin="marketing", marketing_added_at=now - timedelta(days=3))
    person = await make_prospect(db_session, account, lead_origin="marketing")
    await add_activity(db_session, type="email", contact_id=person, created_at=now - timedelta(days=2))

    assert (await notice.plan(db_session, now, ON)).status == "none"


async def test_one_notice_per_approver_per_day_and_it_stays_in_the_app(db_session):
    annie = await _approver(db_session)
    now = MONDAY_NOON_UTC
    await make_account(db_session, name="Loose", lead_origin="marketing", marketing_added_at=now - timedelta(days=3))

    first = await notice.notify(db_session, now, ON)
    again = await notice.notify(db_session, now + timedelta(hours=3), ON)
    next_day = await notice.notify(db_session, now + timedelta(days=1), ON)

    assert (first.created, again.created, next_day.created) == (1, 0, 1)
    rows = await _bells(db_session)
    assert len(rows) == 2 and {r.user_id for r in rows} == {annie}
    assert {r.type for r in rows} == {"lead_pickup_overdue"} and rows[0].title == "1 marketing lead has no SDR yet" and "Loose" in rows[0].body
    assert {r.dedup_key for r in rows} == {f"unassigned_marketing:2026-11-16:{annie}", f"unassigned_marketing:2026-11-17:{annie}"}


async def test_it_never_raises_into_the_caller(db_session, monkeypatch):
    async def boom(*args, **kwargs):
        raise RuntimeError("db went away")

    monkeypatch.setattr(notice.cohort, "leads", boom)
    await _approver(db_session)

    result = await notice.notify(db_session, MONDAY_NOON_UTC, ON)

    assert result.status == "error" and result.created == 0


async def test_with_nobody_to_tell_nothing_is_created(db_session):
    await _routing(db_session, [])
    await make_account(db_session, name="Loose", lead_origin="marketing", marketing_added_at=MONDAY_NOON_UTC - timedelta(days=3))

    result = await notice.notify(db_session, MONDAY_NOON_UTC, ON)

    assert result.status == "no_approvers" and result.created == 0 and await _bells(db_session) == []
