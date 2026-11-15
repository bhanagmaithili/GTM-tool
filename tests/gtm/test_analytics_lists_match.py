"""Every Sales Analytics activity list holds exactly what the number it opens counted.

The lists drifted from their numbers: the calls list kept calls on deals past
the demo (the number leaves them out) and dropped calls to unmatched numbers
(the number keeps them); with a rep picked, lists ignored the region, and the
region itself required the rep to own the record, so their own calls on a
teammate's accounts vanished; the Qualified list paged the whole team's
conversions before picking the rep's; demo lists skipped deals with no account, then
showed deleted ones; and someone under Also selling opened an empty list.
"""
from __future__ import annotations

import uuid
from datetime import timedelta, timezone
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import text

from app.api.v1.endpoints import analytics
from gtm.modules.analytics.facts import deal_facts
from gtm.modules.analytics.meeting_counts import counts as meeting_number
from gtm.modules.analytics.vocabulary import load_stages
from gtm.modules.analytics.window import resolve
from gtm.modules.reports import mail
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import add_activity, insert_row, make_account, make_deal, make_prospect, make_user


@pytest.fixture(autouse=True)
def _fresh_dashboard(monkeypatch):
    monkeypatch.setattr(analytics, "backfill_company_stage_milestones", AsyncMock())
    analytics._dashboard_cache_clear()


async def _people(db_session):
    tag = uuid.uuid4().hex[:6]
    sdr = await make_user(db_session, role="sdr", name=f"Sipra {tag}", email=f"sdr.{tag}@beacon.li")
    ae = await make_user(db_session, role="ae", name=f"Mahesh {tag}", email=f"ae.{tag}@beacon.li")
    return {"tag": tag, "sdr": sdr, "ae": ae}


async def _world(db_session):
    w = await _people(db_session)
    when = utc_now_naive() - timedelta(hours=2)
    us = await make_account(db_session, name="US Co", region="US", sdr_id=w["sdr"], assigned_to_id=w["ae"])
    india = await make_account(db_session, name="India Co", region="India", sdr_id=w["sdr"], assigned_to_id=w["ae"])
    us_contact = await make_prospect(db_session, us, assigned_to_id=w["ae"])
    india_contact = await make_prospect(db_session, india, assigned_to_id=w["ae"])
    w["early"] = await make_deal(db_session, us, stage="demo_done", assigned_to_id=w["ae"], geography="US")
    late = await make_deal(db_session, us, stage="poc_wip", assigned_to_id=w["ae"], geography="US")
    call = dict(type="call", medium="call", source="manual", created_at=when)
    # The SDR's calls: one that connected, on the AE's American contact and deal…
    await add_activity(db_session, **call, created_by_id=w["sdr"], contact_id=us_contact, deal_id=w["early"], call_outcome="connected")
    # …one on a deal past the demo (AE work, not prospecting: off the number)…
    await add_activity(db_session, **call, created_by_id=w["sdr"], contact_id=us_contact, deal_id=late)
    # …and one to a number that matches no contact.
    await add_activity(db_session, **call, created_by_id=w["sdr"])
    # The AE's dial on the India contact.
    await add_activity(db_session, **call, created_by_id=w["ae"], contact_id=india_contact)
    return w


async def _dashboard(db_session, **params):
    return await analytics.sales_dashboard(
        db_session, None, window_days=7, rep_id=params.get("rep_id", []), geography=params.get("geography", []),
        from_date=None, to_date=None, forecast_granularity="month", force_refresh=True,
    )  # fmt: skip


async def _drill(db_session, metric, rep_id, **params):
    return await analytics.sales_activity_drilldown(
        db_session, None, metric=metric, window_days=7, rep_id=rep_id, geography=params.get("geography", []),
        from_date=None, to_date=None, limit=params.get("limit", 50), offset=0,
    )  # fmt: skip


def _row(board, user_id):
    return next(row for row in board.rep_activity if str(row.user_id) == str(user_id))


async def test_the_calls_list_holds_what_the_calls_number_counted(db_session):
    w = await _world(db_session)

    board = await _dashboard(db_session)

    # The unmatched number is on no account, so it is the Unassigned line's, not the SDR's (current-owner rule, 15 Nov 2026).
    assert (_row(board, w["sdr"]).calls, _row(board, w["sdr"]).connected_calls) == (1, 1)
    calls = await _drill(db_session, "calls", w["sdr"])
    # The early deal's call; not the one on the POC deal.
    assert {row.deal_id for row in calls.rows} == {str(w["early"])}
    assert not calls.has_more
    assert [row.deal_id for row in (await _drill(db_session, "connected_calls", w["sdr"])).rows] == [str(w["early"])]


async def test_a_region_is_where_the_work_happened_whoever_owns_the_record(db_session):
    w = await _world(db_session)

    board = await _dashboard(db_session, rep_id=[w["sdr"]], geography=["America"])

    # The SDR's call on the AE's American contact counts; the unmatched one has no region.
    assert _row(board, w["sdr"]).calls == 1
    calls = await _drill(db_session, "calls", w["sdr"], geography=["America"])
    assert [row.deal_id for row in calls.rows] == [str(w["early"])]
    assert (await _drill(db_session, "calls", w["ae"], geography=["America"])).returned_count == 0
    # Touches are calls, emails and LinkedIn: the AE's India dial, and no meetings.
    assert (await _drill(db_session, "total", w["ae"], geography=["Rest of the World"])).returned_count == 1


async def test_the_qualified_list_pages_this_reps_conversions_not_the_teams(db_session):
    w = await _people(db_session)
    other = await make_user(db_session, role="sdr", name=f"Other {w['tag']}", email=f"other.{w['tag']}@beacon.li")
    account = await make_account(db_session, name="Qualified Co")
    now = utc_now_naive()
    # The other SDR's conversions are the newest, so the team's first page holds none of ours.
    for index, sdr in enumerate([w["sdr"], w["sdr"], other, other, other]):
        deal = await make_deal(db_session, account, stage="qualified_lead", sdr_id=sdr)
        await insert_row(db_session, "deal_stage_history", deal_id=deal, from_stage="demo_done", to_stage="qualified_lead", changed_at=now - timedelta(hours=10 - index))

    page = await _drill(db_session, "demos_converted", w["sdr"], limit=2)

    assert (page.returned_count, page.has_more) == (2, False)


async def test_a_demo_on_a_deal_without_an_account_is_in_its_list(db_session):
    w = await _people(db_session)
    deal = await make_deal(db_session, None, stage="demo_done", sdr_id=w["sdr"])
    await insert_row(db_session, "deal_stage_history", deal_id=deal, from_stage="demo_scheduled", to_stage="demo_done", changed_at=utc_now_naive() - timedelta(hours=1))

    board = await _dashboard(db_session)

    assert _row(board, w["sdr"]).demos_done == 1
    assert [row.deal_id for row in (await _drill(db_session, "demos_done", w["sdr"])).rows] == [str(deal)]


async def test_the_dashboard_loads_with_meetings_and_leaves_out_an_ignored_one(db_session):
    w = await _people(db_session)
    account = await make_account(db_session, name="Meeting Co", assigned_to_id=w["ae"])
    when = utc_now_naive() - timedelta(hours=2)
    meeting = dict(
        company_id=account, owner_user_id=w["ae"], status="completed", external_source="tldv", is_internal=False, meeting_type="demo",
        manually_linked=False, created_at=when, updated_at=when,
    )  # fmt: skip
    await insert_row(db_session, "meetings", **meeting, title="Intro", scheduled_at=when)
    ignored = await insert_row(db_session, "meetings", **meeting, title="Not a sale", scheduled_at=when - timedelta(hours=3))
    await insert_row(db_session, "meeting_ignores", meeting_id=ignored, created_by_id=w["ae"], created_at=when)

    board = await _dashboard(db_session)

    assert _row(board, w["ae"]).meetings == 1


async def test_a_simulations_deal_is_on_no_stage_list(db_session):
    from app.api.v1.endpoints import performance

    account = await make_account(db_session, name="Stage Co")
    real = await make_deal(db_session, account, name="Real one", stage="demo_done")
    await make_deal(db_session, account, name="[TEST] Simulation", stage="demo_done")

    rows = await performance.get_pipeline_stage_deals(session=db_session, current_user=None, stage="demo_done", rep_id=[], geography=[])

    assert [str(row.deal_id) for row in rows] == [str(real)]


async def _moved(db_session, deal, *stages):
    for stage in stages:
        await insert_row(db_session, "deal_stage_history", deal_id=deal, from_stage="reprospect", to_stage=stage, changed_at=utc_now_naive() - timedelta(hours=1))


@pytest.mark.parametrize(
    ("metric", "who", "stage"),
    [
        ("demos_scheduled", "sdr", "demo_scheduled"), ("demos_done", "sdr", "demo_done"), ("demos_converted", "sdr", "qualified_lead"),
        ("ae_demos_done", "ae", "demo_done"), ("ae_demos_converted", "ae", "qualified_lead"),
    ],
)  # fmt: skip
async def test_a_deleted_or_simulated_deal_is_on_no_demo_list(db_session, metric, who, stage):
    w = await _people(db_session)
    account = await make_account(db_session, name="Duplicate Co")
    owners = dict(sdr_id=w["sdr"], assigned_to_id=w["ae"], stage=stage)
    live = await make_deal(db_session, account, name="The real one", **owners)
    deleted = await make_deal(db_session, account, name="The duplicate", deleted_at=utc_now_naive(), **owners)
    simulated = await make_deal(db_session, account, name="[TEST] A simulation", **owners)
    for deal in (live, deleted, simulated):
        await _moved(db_session, deal, stage)

    rows = (await _drill(db_session, metric, w[who])).rows

    assert [row.deal_id for row in rows] == [str(live)]


async def test_anyone_with_a_number_has_a_list_behind_it(db_session):
    w = await _people(db_session)
    lead = await make_user(db_session, role="admin", name=f"Head {w['tag']}", email=f"head.{w['tag']}@beacon.li")
    account = await make_account(db_session, name="Their Co", sdr_id=lead, assigned_to_id=lead)
    when = utc_now_naive() - timedelta(hours=2)
    contact = await make_prospect(db_session, account)
    await add_activity(db_session, type="call", medium="call", source="manual", created_at=when, created_by_id=lead, contact_id=contact)
    await insert_row(
        db_session, "meetings", company_id=account, owner_user_id=lead, status="completed", external_source="tldv", is_internal=False, meeting_type="demo",
        manually_linked=False, created_at=when, updated_at=when, title="Intro", scheduled_at=when,
    )  # fmt: skip
    # They own one and sourced the other, on the deal and through its account.
    owned = await make_deal(db_session, account, stage="demo_done", assigned_to_id=lead, sdr_id=w["sdr"])
    sourced = await make_deal(db_session, account, stage="demo_done", assigned_to_id=w["ae"])
    theirs_not = await make_deal(db_session, None, stage="demo_done", assigned_to_id=w["ae"], sdr_id=w["sdr"])
    for deal in (owned, sourced, theirs_not):
        await _moved(db_session, deal, "demo_done")

    assert (await _drill(db_session, "calls", lead)).returned_count == 1
    assert (await _drill(db_session, "meetings", lead)).returned_count == 1
    assert {row.deal_id for row in (await _drill(db_session, "either_demos_done", lead)).rows} == {str(owned), str(sourced)}


async def _meeting(db_session, owner, *, account=None, deal=None):
    when = utc_now_naive() - timedelta(hours=2)
    if account is not None:  # a meeting counts for the account's AE when there's no deal AE (Rakesh, 14 Nov 2026), so the account is the rep's
        await db_session.execute(text("UPDATE companies SET assigned_to_id = :rep WHERE id = :account AND assigned_to_id IS NULL"), {"rep": owner, "account": account})
    await insert_row(
        db_session, "meetings", company_id=account, deal_id=deal, owner_user_id=owner, status="completed", external_source="tldv", is_internal=False, meeting_type="demo",
        manually_linked=False, created_at=when, updated_at=when, title="A call", scheduled_at=when,
    )  # fmt: skip


async def test_the_meetings_number_and_list_use_one_rule(db_session):
    w = await _people(db_session)
    rep = w["ae"]
    # Nothing yet: a fresh prospect. Counts.
    await _meeting(db_session, rep, account=await make_account(db_session, name="Fresh Co"))
    # The only deal left the pipeline, which doesn't make the account late. Counts.
    gone = await make_account(db_session, name="Gone Co")
    await make_deal(db_session, gone, stage="not_a_fit", assigned_to_id=rep)
    await _meeting(db_session, rep, account=gone)
    # The same, with a deleted deal still sitting in Demo scheduled, which says nothing. Counts once.
    deleted = await make_account(db_session, name="Deleted Co")
    await make_deal(db_session, deleted, stage="not_a_fit", assigned_to_id=rep)
    await make_deal(db_session, deleted, stage="demo_scheduled", assigned_to_id=rep, deleted_at=utc_now_naive())
    await _meeting(db_session, rep, account=deleted)
    # Past the demo: a customer's syncs. Doesn't count.
    late = await make_account(db_session, name="Late Co")
    await make_deal(db_session, late, stage="poc_wip", assigned_to_id=rep)
    await _meeting(db_session, rep, account=late)
    # Past the demo, but with a live deal still early. Counts.
    both = await make_account(db_session, name="Both Co")
    await make_deal(db_session, both, stage="poc_wip", assigned_to_id=rep)
    await make_deal(db_session, both, stage="demo_scheduled", assigned_to_id=rep)
    await _meeting(db_session, rep, account=both)
    # On a deal that's Not a fit, or past the demo. Neither counts.
    for stage in ("not_a_fit", "poc_wip"):
        account = await make_account(db_session, name=f"Linked {stage}")
        await _meeting(db_session, rep, account=account, deal=await make_deal(db_session, account, stage=stage, assigned_to_id=rep))

    stages = await load_stages(db_session)
    number = (await meeting_number(db_session, resolve(7, None, None, timezone.utc), await deal_facts(db_session, stages, reps=[], geographies=set()), stages))[rep]

    assert number == 4
    assert (await _drill(db_session, "meetings", rep)).returned_count == number


async def test_work_on_a_test_address_is_on_no_list(db_session):
    w = await _people(db_session)
    account = await make_account(db_session, name="Tested Co", sdr_id=w["sdr"])
    real = await make_prospect(db_session, account, email=f"real.{w['tag']}@tested.example")
    tested = await make_prospect(db_session, account, email="rakesh+tp1@beacon.li")
    call = dict(type="call", medium="call", source="manual", created_at=utc_now_naive() - timedelta(hours=2), created_by_id=w["sdr"])
    await add_activity(db_session, **call, contact_id=real)
    await add_activity(db_session, **call, contact_id=tested)

    assert (await _drill(db_session, "calls", w["sdr"])).returned_count == 1


async def test_an_email_counts_and_is_listed_only_when_its_clearly_an_accounts(db_session):
    """One rule for the number and the list (gtm.modules.mailboxes.privacy): an email filed on a prospect by a guess, with nobody
    from the account on it, is in neither."""
    w = await _people(db_session)
    account = await make_account(db_session, name="Mail Co", domain="mailco.example", assigned_to_id=w["ae"])
    dana = await make_prospect(db_session, account, email=f"dana.{w['tag']}@mailco.example", assigned_to_id=w["ae"])
    sent = dict(type="email", medium="email", source="personal_email_sync", created_at=utc_now_naive() - timedelta(hours=2), created_by_id=w["ae"], contact_id=dana)
    await add_activity(db_session, **sent, email_from=f"ae.{w['tag']}@beacon.li", email_to=f"dana.{w['tag']}@mailco.example", email_subject="Pilot")
    await add_activity(db_session, **sent, email_from=f"ae.{w['tag']}@beacon.li", email_to="partner@vc.example", email_subject="Fund")

    board = await _dashboard(db_session)
    listed = await _drill(db_session, "emails", w["ae"])
    assert _row(board, w["ae"]).emails == listed.returned_count == 1
    assert [row.subject for row in listed.rows] == ["Pilot"]
    # The rebuilt reports count by the same rule.
    now = utc_now_naive()
    assert (await mail.counts(db_session, now - timedelta(days=1), now))[w["ae"]].sent == 1
