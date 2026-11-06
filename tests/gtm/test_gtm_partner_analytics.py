"""Partnerships analytics and plan (spec 46.9): the partner numbers, and the team target with its credited deals."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta

import pytest
from sqlalchemy import text

from gtm.modules.analytics.partners_view import partners_view
from gtm.modules.plan import partner_plan, partner_target
from gtm.platform import workspace
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, insert_row, make_account, make_deal, make_user, token_for

pytestmark = pytest.mark.asyncio

NOW = utc_now_naive()


async def _team(session) -> uuid.UUID:
    shahruk = await make_user(session, role="ae", name="Shahruk")
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'partner_workspace', true)"), {"id": shahruk})
    return shahruk


async def _moved(session, deal_id, stage: str, at: datetime) -> None:
    await insert_row(session, "deal_stage_history", id=uuid.uuid4(), deal_id=deal_id, from_stage=None, to_stage=stage, changed_at=at)


async def _partner_deal(session, company, name: str, stage: str, *, value: float | None = None, owner=None) -> uuid.UUID:
    deal = await make_deal(session, company, name=name, stage=stage, workspace="partner", assigned_to_id=owner)
    await session.execute(text("UPDATE deals SET value = :v, stage_entered_at = :at WHERE id = :id"), {"v": value, "at": NOW - timedelta(days=3), "id": deal})
    return deal


async def _sales_deal(session, company, partner, name: str, role: str, stage: str, value: float, closed: date | None) -> uuid.UUID:
    deal = await make_deal(session, company, name=name, stage=stage)
    await session.execute(text("UPDATE deals SET source_partner_company_id = :p, partner_role = :r, first_year_acv = :v, close_date = :c WHERE id = :id"), {"p": partner, "r": role, "v": value, "c": closed, "id": deal})
    return deal


async def _seed(session):
    shahruk = await _team(session)
    devsinc = await make_account(session, name="Devsinc", domain="devsinc.example")
    mako = await make_account(session, name="Mako IT Lab", domain="mako.example")
    client = await make_account(session, name="Globex", domain="globex.example")
    other = await make_account(session, name="Initech", domain="initech.example")
    first = await _partner_deal(session, devsinc, "Devsinc - Partnership", "p_first_meeting_done", owner=shahruk)
    await _moved(session, first, "p_first_meeting_done", NOW - timedelta(days=5))
    signed = await _partner_deal(session, mako, "Mako - Partnership", "p_signed", value=60000, owner=shahruk)
    await _moved(session, signed, "p_signed", datetime(2026, 11, 20))
    await _partner_deal(session, other, "Initech - Partnership", "p_signed", value=None, owner=shahruk)  # signed with no value yet: not counted
    await _partner_deal(session, client, "PWC - Partnership", "demo_scheduled", owner=shahruk)  # moved over with a Sales stage
    await _sales_deal(session, client, devsinc, "Globex - Beacon", "sourced", "closed_won", 100000, date(2026, 12, 5))
    await _sales_deal(session, client, devsinc, "Globex - Add-on", "influenced", "closed_won", 40000, date(2026, 12, 6))  # influenced: shown, not counted
    await _sales_deal(session, other, mako, "Initech - Beacon", "co_sell", "demo_done", 80000, None)  # open
    await make_deal(session, client, name="Plain sales deal", stage="closed_won")  # no partner: never counts
    return shahruk


async def test_the_target_counts_partner_sourced_and_co_sold_wins_and_signed_partner_deals_with_a_value(db_session):
    await _seed(db_session)

    items = await partner_target.credited(db_session)

    assert {(item.name, item.kind, float(item.arr)) for item in items} == {("Globex - Beacon", "sourced", 100000.0), ("Mako - Partnership", "partner_deal", 60000.0)}
    plan = await partner_plan.partner_plan(db_session, date(2026, 12, 31))
    assert (plan.target_arr, plan.target_deals, plan.attained_arr, plan.attained_deals) == (1180000.0, 32, 160000.0, 2)
    assert round(plan.pct_arr, 3) == round(160000 / 1180000, 3) and plan.on_pace is False  # straight-line pace by end of December is about 0.15 of the year
    assert partner_target.elapsed(date(2026, 10, 1)) == 0 and partner_target.elapsed(date(2027, 9, 1)) == 1


async def test_partner_analytics_counts_stages_milestones_and_what_partners_brought_in(db_session):
    await _seed(db_session)
    await insert_row(db_session, "sourcing_accounts", id=uuid.uuid4(), section="partner", motion="M3", domain="a.example", company_name="A", status="approved", research="{}", reviewed_at=NOW - timedelta(days=2), created_at=NOW - timedelta(days=3), is_test=False)
    await insert_row(db_session, "sourcing_accounts", id=uuid.uuid4(), section="partner", motion="M3", domain="b.example", company_name="B", status="pending_review", research="{}", created_at=NOW - timedelta(days=1), is_test=False)
    await insert_row(db_session, "sourcing_accounts", id=uuid.uuid4(), section="sales", motion="M1", domain="c.example", company_name="C", status="approved", research="{}", created_at=NOW - timedelta(days=1), is_test=False)

    answer = await partners_view(db_session, 90, NOW)

    assert (answer.sourced, answer.approved) == (2, 1)  # partner rows only, and a sales row never counts
    by_stage = {row.stage: (row.deals, row.value) for row in answer.stages}
    assert by_stage["p_first_meeting_done"] == (1, 0.0) and by_stage["p_signed"] == (2, 60000.0)
    assert by_stage["demo_scheduled"] == (1, 0.0) and {row.stage: row.group for row in answer.stages}["demo_scheduled"] == "other"  # shown, not dropped
    assert {m.key: (m.reached, m.now) for m in answer.milestones}["first_meeting"] == (1, 1)
    roles = {row.role: (row.open_deals, row.open_value, row.won_deals, row.won_value) for row in answer.sales_deals_by_role}
    assert roles == {"sourced": (0, 0.0, 1, 100000.0), "influenced": (0, 0.0, 1, 40000.0), "co_sell": (1, 80000.0, 0, 0.0)}
    assert {entry.partner for entry in answer.by_partner} == {"Devsinc", "Mako IT Lab"}
    assert (answer.target.attained_arr, answer.target.attained_deals) == (160000.0, 2)


async def test_only_someone_working_in_partnerships_reads_them_and_sales_deals_are_not_in_the_partner_stages(api, db_session):
    shahruk = await _seed(db_session)
    rep = await make_user(db_session, role="ae", name="Sales Rep")
    await db_session.commit()

    for path in ("/api/v2/analytics/partners", "/api/v2/plan/partners"):
        assert (await api.get(path, headers=bearer(token_for(rep, "ae")))).status_code == 403
        assert (await api.get(path, headers={**bearer(token_for(shahruk, "ae")), workspace.HEADER: "partner"})).status_code == 200
    stages = (await api.get("/api/v2/analytics/partners", headers={**bearer(token_for(shahruk, "ae")), workspace.HEADER: "partner"})).json()["stages"]
    assert {row["stage"] for row in stages} >= {"p_identified", "p_signed"} and "closed_won" not in {row["stage"] for row in stages}
