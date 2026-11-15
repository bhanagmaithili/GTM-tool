"""Partnerships analytics for the whole funnel: every figure counts the partner workspace's rows and ignores a Sales row beside it."""
from __future__ import annotations

import json
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import event, text

from gtm.modules.analytics.partner_funnel import credited_ae, partner_funnel
from gtm.modules.analytics.window import resolve, zone
from gtm.platform import workspace
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, insert_row, make_account, make_deal, make_prospect, make_user, token_for
from tests.gtm.test_gtm_campaign_funnel import campaign, contact_in, replied, sent
from tests.gtm.test_gtm_outreach import rep_actor

pytestmark = pytest.mark.asyncio
NOW = utc_now_naive()


async def run(session, days: int = 30):
    window = resolve(days, None, None, zone({}), NOW)
    return await partner_funnel(session, window, days, NOW)


async def partner_account(session, name: str, *, ae=None, sdr=None, status: str | None = None, tier: str | None = None, **columns) -> uuid.UUID:
    company = await make_account(session, name=name, domain=f"{name.lower().replace(' ', '')}{uuid.uuid4().hex[:4]}.example", **columns)
    await insert_row(session, "company_workspace", company_id=company, workspace="partner", ae_id=ae, sdr_id=sdr, status=status, tier=tier, created_at=NOW - timedelta(days=2), updated_at=NOW)
    return company


async def test_accounts_count_partner_rows_by_status_tier_and_owner_and_ignore_sales_accounts(db_session):
    ada, sam = await make_user(db_session, role="ae", name="Ada"), await make_user(db_session, role="sdr", name="Sam")
    one = await partner_account(db_session, "Devsinc", ae=ada, sdr=sam, tier="A")
    await partner_account(db_session, "Mako", ae=ada, status="not_a_fit")
    await partner_account(db_session, "Old", created_at=NOW)
    await make_account(db_session, name="Sales only", assigned_to_id=ada, account_status="active")  # a Sales account: never counted
    await make_deal(db_session, one, name="Devsinc deal", stage="p_identified", workspace="partner")

    answer = (await run(db_session)).accounts

    assert (answer.total, answer.added, answer.with_open_deal, answer.without_ae, answer.without_sdr) == (3, 3, 1, 1, 2)
    assert {c.key: c.count for c in answer.by_status} == {"active": 2, "not_a_fit": 1}
    assert {c.key: c.count for c in answer.by_tier} == {"A": 1, "No tier": 2}
    assert {c.label: c.count for c in answer.by_ae} == {"Ada": 2, "Unassigned": 1} and {c.label: c.count for c in answer.by_sdr} == {"Sam": 1, "Unassigned": 2}


async def test_prospecting_counts_people_at_partner_accounts_and_ignores_a_sales_account_s_people(db_session):
    mine = await partner_account(db_session, "Devsinc")
    empty = await partner_account(db_session, "Nobody yet")
    sales = await make_account(db_session, name="Globex")
    await make_prospect(db_session, mine, prospect_status="ready", phone="+1 555", linkedin_url="https://linkedin.com/in/a")
    await make_prospect(db_session, mine, prospect_status="pending_review", email="")
    await make_prospect(db_session, mine, prospect_status="rejected", do_not_contact=True)
    await make_prospect(db_session, mine, prospect_status="ready", created_at=NOW - timedelta(days=90))  # found long ago
    await make_prospect(db_session, sales, prospect_status="ready")
    del empty

    answer = (await run(db_session)).prospecting

    assert (answer.people, answer.found, answer.found_approved, answer.found_waiting, answer.found_rejected) == (4, 3, 1, 1, 1)
    assert (answer.accounts_with_people, answer.accounts_without_people, answer.with_phone, answer.with_linkedin, answer.do_not_contact) == (1, 1, 1, 1, 1)


async def test_outreach_is_the_partner_campaigns_by_channel_and_rep_and_ignores_a_sales_campaign(db_session):
    rep = await rep_actor(db_session)
    partner_seq, sales_seq = await campaign(db_session, rep, "Partner"), await campaign(db_session, rep, "Sales")
    _, dana_co, first = await contact_in(db_session, rep, partner_seq, "Dana")
    _, eli_co, second = await contact_in(db_session, rep, partner_seq, "Eli")
    _, _, other = await contact_in(db_session, rep, sales_seq, "Sales")
    for company in (dana_co, eli_co):  # the rep is the partner AE of both accounts: that is what credits them
        await insert_row(db_session, "company_workspace", company_id=company, workspace="partner", ae_id=rep.user_id, created_at=NOW, updated_at=NOW)
    await db_session.execute(text("UPDATE sequences SET workspace = 'partner' WHERE id = :id"), {"id": partner_seq})
    await sent(db_session, first, 0, 5)
    await sent(db_session, second, 0, 4, kind="call", outcome="connected")
    await sent(db_session, other, 0, 3)
    await replied(db_session, first, 2, tone="positive")
    await replied(db_session, other, 1, tone="positive")

    answer = (await run(db_session)).outreach

    assert (answer.total.sent, answer.total.replies, answer.total.positive, answer.total.dials, answer.total.connected, answer.campaigns) == (1, 1, 1, 1, 1, 1)
    assert {line.key: (line.sent, line.dials) for line in answer.by_channel} == {"email": (1, 0), "call": (0, 1)}
    assert [(line.label, line.sent, line.replies) for line in answer.by_rep] == [("Ada Rep", 1, 1)]


async def _meeting(session, company, *, space: str, deal=None, status: str = "scheduled", days_ago: float = 1, internal: bool = False) -> None:
    at = NOW - timedelta(days=days_ago)
    await insert_row(session, "meetings", title="Intro", company_id=company, deal_id=deal, scheduled_at=at, created_at=at, updated_at=at, attendees=[], is_internal=internal, status=status, meeting_type="discovery", manually_linked=True, external_source="manual", workspace=space)


async def test_meetings_count_for_the_deals_ae_else_the_accounts_ae_else_unassigned_and_only_partner_ones(db_session):
    ada, bo = await make_user(db_session, role="ae", name="Ada"), await make_user(db_session, role="ae", name="Bo")
    with_deal = await partner_account(db_session, "Devsinc", ae=bo)
    no_deal = await partner_account(db_session, "Mako", ae=ada)
    nobody = await partner_account(db_session, "Orphan")
    deal = await make_deal(db_session, with_deal, name="Devsinc deal", stage="p_first_meeting_scheduled", workspace="partner", assigned_to_id=ada)
    await _meeting(db_session, with_deal, space="partner", deal=deal, status="completed", days_ago=3)  # the deal's AE (Ada), not the account's (Bo)
    await _meeting(db_session, no_deal, space="partner", status="no_show", days_ago=2)  # the account's AE
    await _meeting(db_session, nobody, space="partner", days_ago=1)  # unassigned
    await _meeting(db_session, nobody, space="partner", status="cancelled")  # cancelled
    await _meeting(db_session, nobody, space="partner", internal=True)  # internal
    await _meeting(db_session, with_deal, space="sales")  # a Sales meeting on the same account
    await _meeting(db_session, with_deal, space="partner", days_ago=-3)  # in the future: outside the window

    answer = (await run(db_session)).meetings

    assert (answer.booked, answer.held, answer.no_show, answer.unassigned) == (3, 1, 1, 1)
    by = {line.label: (line.booked, line.held, line.no_show) for line in answer.by_ae}
    assert by == {"Ada": (2, 1, 1), "Unassigned": (1, 0, 0)}
    assert credited_ae(None, None) is None


async def _moved(session, deal, stage: str, days_ago: float) -> None:
    await insert_row(session, "deal_stage_history", deal_id=deal, from_stage=None, to_stage=stage, changed_at=NOW - timedelta(days=days_ago))


async def test_deals_split_by_rep_with_cycle_times_and_stuck_deals_from_the_partner_stages_only(db_session):
    ada, bo = await make_user(db_session, role="ae", name="Ada"), await make_user(db_session, role="ae", name="Bo")
    company = await partner_account(db_session, "Devsinc")
    sales_company = await make_account(db_session, name="Globex")

    def entered(days: int):
        return {"stage_entered_at": NOW - timedelta(days=days), "value": 1000}

    fresh = await make_deal(db_session, company, name="Fresh", stage="p_identified", workspace="partner", assigned_to_id=ada, **entered(2))
    stuck = await make_deal(db_session, company, name="Stuck", stage="p_pilot_live", workspace="partner", assigned_to_id=ada, **entered(80))  # limit 30
    await make_deal(db_session, company, name="Signed", stage="p_signed", workspace="partner", assigned_to_id=bo, **entered(80))  # no stall limit at Signed
    await make_deal(db_session, company, name="Lost", stage="p_lost", workspace="partner", assigned_to_id=bo, **entered(80))
    await make_deal(db_session, sales_company, name="Sales stuck", stage="demo_done", assigned_to_id=ada, **entered(200))  # Sales deal: never counts
    await _moved(db_session, fresh, "p_identified", 20)
    await _moved(db_session, fresh, "p_first_meeting_done", 10)
    await _moved(db_session, stuck, "p_identified", 30)
    await _moved(db_session, stuck, "p_first_meeting_done", 22)  # sat 8 days at Identified

    answer = (await run(db_session)).deals

    assert (answer.open, answer.open_value, answer.stuck) == (3, 3000.0, 1)
    assert {rep.label: (rep.early, rep.pilot, rep.signed, rep.closed, rep.stuck) for rep in answer.by_rep} == {"Ada": (1, 1, 0, 0, 1), "Bo": (0, 0, 1, 1, 0)}
    assert [(d.name, d.stage, d.limit) for d in answer.stuck_deals] == [("Stuck", "p_pilot_live", 30)]
    cycle = {c.stage: (c.moves, c.median_days) for c in answer.cycle}
    assert cycle == {"p_identified": (2, 9.0)}  # 10 and 8 days: median 9


async def test_the_stall_limits_come_from_the_partner_funnel_settings(db_session):
    company = await partner_account(db_session, "Devsinc")
    await db_session.execute(text("UPDATE workspace_settings SET partner_funnel_config = CAST(:c AS jsonb) WHERE id = 1"), {"c": json.dumps({"stuck_thresholds_days": {"p_identified": 3}})})
    await make_deal(db_session, company, name="Slow", stage="p_identified", workspace="partner", stage_entered_at=NOW - timedelta(days=15))

    answer = (await run(db_session)).deals

    assert [(d.name, d.limit) for d in answer.stuck_deals] == [("Slow", 3)]


async def test_the_page_runs_in_a_bounded_number_of_queries_however_many_rows(db_session):
    ada = await make_user(db_session, role="ae", name="Ada")
    for index in range(12):
        company = await partner_account(db_session, f"Partner {index}", ae=ada)
        await make_deal(db_session, company, name=f"Deal {index}", stage="p_identified", workspace="partner", assigned_to_id=ada, stage_entered_at=NOW)
        await make_prospect(db_session, company, prospect_status="ready")
        await _meeting(db_session, company, space="partner")
    seen: list[str] = []
    engine = db_session.bind.sync_engine if hasattr(db_session.bind, "sync_engine") else None
    if engine is None:
        pytest.skip("no engine to count on")
    listener = lambda *args: seen.append(args[2])  # noqa: E731
    event.listen(engine, "before_cursor_execute", listener)
    try:
        await run(db_session)
        few = len(seen)
        seen.clear()
        for index in range(12, 24):
            company = await partner_account(db_session, f"Partner {index}", ae=ada)
            await make_deal(db_session, company, name=f"Deal {index}", stage="p_identified", workspace="partner", assigned_to_id=ada, stage_entered_at=NOW)
        seen.clear()
        await run(db_session)
    finally:
        event.remove(engine, "before_cursor_execute", listener)
    assert len(seen) == few  # twice the rows, the same number of queries


async def test_the_endpoint_is_for_people_in_partnerships_only(api, db_session):
    plain = await make_user(db_session, role="ae", name="Plain")
    member = await make_user(db_session, role="ae", name="Member")
    await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'partner_workspace', true)"), {"id": member})
    await db_session.commit()

    denied = await api.get("/api/v2/analytics/partners/funnel", headers=bearer(token_for(plain, "ae")))
    allowed = await api.get("/api/v2/analytics/partners/funnel", headers={**bearer(token_for(member, "ae")), workspace.HEADER: "partner"})

    assert denied.status_code == 403
    assert allowed.status_code == 200 and set(allowed.json()) == {"window_days", "accounts", "prospecting", "outreach", "meetings", "deals"}


async def test_the_shared_campaign_funnel_route_is_unchanged_for_sales_and_shows_partner_campaigns_only_under_the_partner_header(api, db_session):
    rep = await rep_actor(db_session)
    partner_seq, sales_seq = await campaign(db_session, rep, "Partner"), await campaign(db_session, rep, "Sales")
    _, _, one = await contact_in(db_session, rep, partner_seq, "Dana")
    _, _, two = await contact_in(db_session, rep, sales_seq, "Sam")
    await db_session.execute(text("UPDATE sequences SET workspace = 'partner' WHERE id = :id"), {"id": partner_seq})
    await sent(db_session, one, 0, 3)
    await sent(db_session, two, 0, 3)
    member = await make_user(db_session, role="admin", name="Head")
    await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'partner_workspace', true)"), {"id": member})
    await db_session.commit()
    headers = bearer(token_for(member, "admin"))

    sales = await api.get("/api/v2/analytics/campaigns/funnel", params={"window_days": 7}, headers=headers)
    partner = await api.get("/api/v2/analytics/campaigns/funnel", params={"window_days": 7}, headers={**headers, workspace.HEADER: "partner"})

    assert [c["id"] for c in sales.json()["campaigns"]] == [str(sales_seq)] and sales.json()["total"]["sent"] == 1
    assert [c["id"] for c in partner.json()["campaigns"]] == [str(partner_seq)] and partner.json()["total"]["sent"] == 1
