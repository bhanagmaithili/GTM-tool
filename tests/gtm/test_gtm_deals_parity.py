"""The rebuilt pipeline must compute what the classic board computes, deal by deal.

Engagement is the exception, on purpose: the classic board counted outreach domains, unanswered calls and
notes as the client's touches. The rebuilt rules are held by tests/gtm/test_gtm_engagement*.py instead.
"""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from app.repositories.deal import DealRepository
from app.services.deal_flags import compute_deal_flags
from gtm.modules.deals import meddpicc
from gtm.modules.deals.board import board
from gtm.modules.deals.filters import DealFilters
from tests.gtm.factories import add_activity, link_stakeholder, make_account, make_deal, make_prospect
from gtm.platform.types import utc_now_naive


async def test_board_numbers_match_the_classic_board(db_session):
    now = utc_now_naive()
    account = await make_account(db_session)
    buyer = await make_prospect(db_session, account, email="ana@acme.example")
    quiet = await make_deal(db_session, account, name="Quiet", stage="qualified_lead", stage_entered_at=now - timedelta(days=40))
    busy = await make_deal(
        db_session,
        account,
        name="Busy",
        stage="poc_wip",
        stage_entered_at=now - timedelta(days=2),
        qualification={
            "meddpicc": {"metrics": 3, "champion": 2, "competition": "2", "economic_buyer": "high"},
            "meddpicc_details": {"metrics": {"notes": "Cuts onboarding by 40%", "updated_at": now.isoformat()}, "champion": {"summary": "Head of PS"}},
        },
    )
    won = await make_deal(db_session, account, name="Won", stage="closed_won", stage_entered_at=now - timedelta(days=90))
    await link_stakeholder(db_session, busy, buyer, "champion")
    await add_activity(db_session, deal_id=busy, type="email", source="gmail", email_from="rep@beacon.li", email_subject="Pricing proposal", created_at=now - timedelta(days=1))
    # A bulk sender counts for neither side; a rep's logged call is the seller's work only.
    await add_activity(db_session, deal_id=busy, type="email", source="gmail", email_from="news@email.vendor.example", created_at=now - timedelta(hours=2))
    await add_activity(db_session, contact_id=buyer, type="call", source="manual", content="They agreed to move forward with the POC", created_at=now - timedelta(hours=5))
    await add_activity(db_session, contact_id=buyer, type="meeting", source="google_calendar", content="Security review", created_at=now - timedelta(days=3))
    await add_activity(db_session, deal_id=quiet, type="stage_change", source="system", content="Stage moved", created_at=now - timedelta(days=40))
    await add_activity(db_session, deal_id=quiet, type="email", email_from="ana@acme.example", email_subject="Re: budget", created_at=now - timedelta(days=9))

    legacy = {d.id: d for deals in (await DealRepository(db_session).board("deal")).values() for d in deals}
    rebuilt = {c.id: c for c in (await board(db_session, DealFilters(), "UTC")).items}

    for deal_id in (quiet, busy, won):
        old, new = legacy[deal_id], rebuilt[deal_id]
        assert (old.days_in_stage, old.is_stalled, old.stall_threshold_days) == (new.days_in_stage, new.stalled, new.stall_threshold_days)
        assert (old.meddpicc_score, old.forecast_category, old.contact_count) == (new.meddpicc_score, new.forecast_category, new.contact_count)
    assert rebuilt[quiet].stalled and not rebuilt[won].stalled
    # Where the classic board's engagement was wrong: the bulk mail is nobody's, the call nobody picked up is ours only.
    busy_now = rebuilt[busy].engagement
    assert (busy_now.state, busy_now.last_rep.label, busy_now.last_client.label) == ("engaged", "Call", "Meeting held")
    assert rebuilt[quiet].engagement.state == "waiting_on_us" and rebuilt[won].engagement.state == "not_started"


@pytest.mark.parametrize(
    "qualification",
    [
        None,
        {"meddpicc": {}},
        {"meddpicc": {field: 3 for field in meddpicc.LABELS}, "meddpicc_details": {field: {"notes": "x"} for field in meddpicc.LABELS}},
        {"meddpicc": {"metrics": 3}, "meddpicc_details": {"metrics": {"notes": "old", "updated_at": "2020-01-01T00:00:00Z"}}},
        {"meddpicc": {"champion": 1, "competition": "3"}, "meddpicc_details": {"competition": {"tags": ["direct_competitor"]}}},
    ],
)
def test_flags_match_the_classic_matrix(qualification):
    now = datetime(2026, 10, 27)
    legacy = compute_deal_flags(qualification, now=now)
    mine = meddpicc.flag_matrix(qualification, now=now)
    assert mine["flags"] == legacy["flags"] and mine["forecast_category"] == legacy["forecast_category"]
    assert (mine["blockers"], mine["yellows"]) == (legacy["flag_blockers"], legacy["flag_yellows"])
