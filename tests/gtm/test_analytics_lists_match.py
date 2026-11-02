"""Every Sales Analytics activity list holds exactly what the number it opens counted.

The lists drifted from their numbers: the calls list kept calls on deals past
the demo (the number leaves them out) and dropped calls to unmatched numbers
(the number keeps them); with a rep picked, lists ignored the region, and the
region itself required the rep to own the record, so their own calls on a
teammate's accounts vanished; the Qualified list paged the whole team's
conversions before picking the rep's; and demo lists skipped deals with no account.
"""
from __future__ import annotations

import uuid
from datetime import timedelta
from unittest.mock import AsyncMock

import pytest

from app.api.v1.endpoints import analytics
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
    us = await make_account(db_session, name="US Co", region="US")
    india = await make_account(db_session, name="India Co", region="India")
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

    assert (_row(board, w["sdr"]).calls, _row(board, w["sdr"]).connected_calls) == (2, 1)
    calls = await _drill(db_session, "calls", w["sdr"])
    # The early deal's call and the unmatched one; not the one on the POC deal.
    assert {row.deal_id for row in calls.rows} == {str(w["early"]), None}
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
    account = await make_account(db_session, name="Meeting Co")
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
