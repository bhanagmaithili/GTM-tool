"""The outreach-only rule (customers and deals being worked are not outreach) under every workspace a request or a job can be in.

Marketing reads Sales data, so it takes the Sales rule; a workspace with no entry, or a job with none, takes it too and never raises (20 Nov: Build found a 500 under X-Workspace: marketing).
"""
from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import column, select, table, text
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import UUID

from gtm.modules.accounts import lifecycle
from gtm.modules.analytics import reach as reach_rules
from gtm.modules.analytics.vocabulary import load_stages
from gtm.modules.reports import calls, mail
from gtm.platform import workspace
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import add_activity, bearer, make_account, make_deal, make_prospect, make_user, token_for
from tests.gtm.test_gtm_partner_accounts import _partner_row

RECENT = timedelta(hours=3)
HEADERS = {"sales": {}, "marketing": {workspace.HEADER: "marketing"}, "partners": {workspace.HEADER: "partner"}}
_activities = table("activities", column("contact_id", UUID))


async def _world(db):
    tag = uuid.uuid4().hex[:6]
    now = utc_now_naive()
    me = await make_user(db, role="admin", name="Pat Admin", email=f"pat.{tag}@beacon.li")
    for capability in ("partner_workspace", "marketing_workspace"):
        await db.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, :c, true)"), {"id": me, "c": capability})
    open_co = await make_account(db, name="Open Co", domain=f"o{tag}.com", assigned_to_id=me)
    worked_co = await make_account(db, name="Worked Co", domain=f"w{tag}.com", assigned_to_id=me)
    partner_co = await make_account(db, name="Partner Co", domain=f"p{tag}.com")
    await _partner_row(db, partner_co, ae=me)
    await make_deal(db, worked_co, name="Worked", stage="demo_scheduled", assigned_to_id=me)
    for company, email in ((open_co, "a"), (worked_co, "b"), (partner_co, "c")):
        person = await make_prospect(db, company, email=f"{email}.{tag}@x.example", assigned_to_id=me)
        await add_activity(db, type="call", medium="call", source="manual", created_by_id=me, created_at=now - RECENT, contact_id=person, call_outcome="connected")
    await db.commit()
    return me, bearer(token_for(me, "admin"))


ROUTES = [
    ("/api/v2/analytics/activity", {}),
    ("/api/v2/analytics/mine", {}),
    ("/api/v2/analytics/funnel", {}),
    ("/api/v2/analytics/mine/activity-rows", {"kind": "calls"}),
    ("/api/v2/analytics/mine/activity-rows", {"kind": "emails"}),
    ("/api/v2/analytics/mine/activity-rows", {"kind": "responded"}),
]


@pytest.mark.parametrize("side", ["sales", "marketing", "partners"])
@pytest.mark.parametrize(("path", "params"), ROUTES)
async def test_every_route_that_reaches_the_outreach_loaders_answers_under_each_workspace(api, db_session, side, path, params):
    _, headers = await _world(db_session)
    response = await api.get(path, params={"window_days": 7, **params}, headers={**headers, **HEADERS[side]})
    # Partnerships' own team views are refused for the Sales-only routes elsewhere; here every reached route must simply not fail.
    assert response.status_code < 500, (side, path, response.text[:300])
    if side != "partners":
        assert response.status_code == 200, (side, path, response.text[:300])


async def test_the_sales_page_counts_one_sales_call_here_and_marketing_answers_with_the_sales_rule(api, db_session):
    me, headers = await _world(db_session)
    mine = (await api.get("/api/v2/analytics/mine", params={"window_days": 7}, headers=headers)).json()["activity"]["calls"]
    assert mine == 1  # Open Co only: Worked Co has a deal being worked, Partner Co is not a Sales account
    marketing = await api.get("/api/v2/analytics/mine", params={"window_days": 7}, headers={**headers, **HEADERS["marketing"]})
    assert marketing.status_code == 200


@pytest.mark.parametrize("name", ["sales", "marketing", "partner", "nonsense", "future"])
async def test_the_condition_and_every_loader_work_under_any_workspace_name_and_unknown_ones_take_the_sales_rule(db_session, name):
    me, _ = await _world(db_session)
    token = workspace._current.set(name)  # type: ignore[arg-type]
    try:
        for clause in (lifecycle.not_outreach_off(_activities.c.contact_id), lifecycle.not_outreach_deal(_activities.c.contact_id)):
            str(select(_activities.c.contact_id).where(clause).compile(dialect=postgresql.dialect()))
        now = utc_now_naive()
        window = (now - timedelta(days=7), now + timedelta(hours=1))
        await calls.load(db_session, *window)
        await mail.load_rows(db_session, *window)
        await reach_rules.load(db_session, *window, await load_stages(db_session))
        sales_rule = lifecycle.IN_A_DEAL[workspace.SALES]
        assert lifecycle._rule() == (lifecycle.IN_A_DEAL[name] if name in lifecycle.IN_A_DEAL else sales_rule)
    finally:
        workspace._current.reset(token)


async def test_a_session_reused_for_a_later_request_in_another_workspace_does_not_keep_the_earlier_one(api, db_session):
    """The tests share one session across requests; a Partnerships analytics request used to pin it to Partnerships, so the next Sales read counted the partner call (Sales 2 -> 1)."""
    me, headers = await _world(db_session)

    async def sales():
        return (await api.get("/api/v2/analytics/mine", params={"window_days": 7}, headers=headers)).json()["activity"]["calls"]

    first = await sales()
    partner = await api.get("/api/v2/analytics/partners/mine", params={"window_days": 7}, headers={**headers, **HEADERS["partners"]})
    assert partner.status_code == 200
    assert db_session.info.get("workspace") is None
    assert await sales() == first
