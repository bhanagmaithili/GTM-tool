"""The FY27 sales plan in the CRM (owner decisions, 2026-10-27): attainment only, no pay.

SDRs earn points for qualified first meetings (2 for M1, 1 for M2/M4), per account, outbound only. AEs mark
each first meeting; a deal that reaches a POC counts it anyway. AEs are measured on first-year ACV won.
"""
from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from gtm.modules.plan import activity
from gtm.modules.plan.calendar import add_business_days, fiscal_year_of
from tests.gtm.factories import bearer, insert_row, make_account, make_deal, make_user, token_for

ALL_CHECKS = {"vp_attended": True, "economic_buyer": True, "pain": True, "timeline": True, "roi": True}


def days_ago(n: int) -> datetime:
    return (datetime.now(UTC) - timedelta(days=n)).replace(tzinfo=None, hour=15, minute=0, second=0, microsecond=0)


def _earlier_this_month(days: int = 1) -> datetime:
    """That many days ago, unless that's last month: a month's points only count that month's meetings, so these would fail early in a month. They stay in order."""
    return max(days_ago(days), days_ago(0).replace(day=1, hour=3 - days, minute=0, second=0, microsecond=0))


async def _meeting(db, account, deal=None, at: datetime | None = None, status: str = "completed", **columns) -> str:
    row = await insert_row(db, "meetings", title=columns.pop("title", "Discovery call"), company_id=account, deal_id=deal, scheduled_at=at or _earlier_this_month(),
                           status=status, manually_linked=False, **columns)  # fmt: skip
    return str(row)


async def _on_plan(api, admin: str, *people: tuple[object, str, str | None]) -> None:
    body = [{"user_id": str(uid), "plan_role": role, "starts_on": starts} for uid, role, starts in people]
    response = await api.put("/api/v2/plan/people", json=body, headers=bearer(admin))
    assert response.status_code == 200, response.text


async def test_an_ae_marks_a_first_meeting_and_the_sdr_earns_points_by_the_accounts_motion(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    ae = await make_user(db_session, role="ae", name="Pravalika")
    sdr = await make_user(db_session, role="sdr", name="Mahesh")
    other_ae = token_for(await make_user(db_session, role="ae"), "ae")
    await _on_plan(api, admin, (ae, "ae", None), (sdr, "sdr", None))
    account = await make_account(db_session, name="Acme", domain="acme.example", assigned_to_id=ae, sdr_id=sdr)
    deal = await make_deal(db_session, account, assigned_to_id=ae, sdr_id=sdr)
    meeting = await _meeting(db_session, account, deal)

    detail = (await api.get(f"/api/v2/plan/meetings/{meeting}", headers=bearer(token_for(ae, "ae")))).json()
    assert detail["first_meeting"]["status"] == "waiting" and detail["can_decide"] is True
    assert [m["key"] for m in detail["motions"]] == ["M1", "M2", "M4"]

    mark = f"/api/v2/plan/meetings/{meeting}"
    assert (await api.put(mark, json={"outcome": "qualified", "motion": "M1", "checks": ALL_CHECKS}, headers=bearer(other_ae))).status_code == 403
    missing = await api.put(mark, json={"outcome": "qualified", "motion": "M1", "checks": {**ALL_CHECKS, "roi": False}}, headers=bearer(token_for(ae, "ae")))
    assert missing.status_code == 422 and "ROI" in missing.text
    assert (await api.put(mark, json={"outcome": "qualified", "checks": ALL_CHECKS}, headers=bearer(token_for(ae, "ae")))).status_code == 422
    done = await api.put(mark, json={"outcome": "qualified", "motion": "M1", "checks": ALL_CHECKS, "note": "VP PS and CFO joined"}, headers=bearer(token_for(ae, "ae")))
    assert done.status_code == 200, done.text
    assert (done.json()["status"], done.json()["points"], done.json()["counted"]) == ("qualified", 2, True)
    assert (await db_session.scalar(text("SELECT motion FROM companies WHERE id = :id"), {"id": account})) == "M1"

    card = (await api.get("/api/v2/plan/me", headers=bearer(token_for(sdr, "sdr")))).json()
    assert card["plan_role"] == "sdr"
    assert (card["sdr"]["points"], card["sdr"]["quota"], card["sdr"]["attainment"]) == (2, 15, 13.3)
    assert [m["key"] for m in card["sdr"]["activity"]] == ["accounts_scored", "touches", "dials", "qualified_meetings"]


async def test_an_account_earns_once_in_its_window_and_a_no_show_or_a_no_leaves_room_for_the_next_meeting(api, db_session):
    admin_id = await make_user(db_session, role="admin")
    admin = token_for(admin_id, "admin")
    sdr = await make_user(db_session, role="sdr")
    await _on_plan(api, admin, (sdr, "sdr", None))
    account = await make_account(db_session, name="Globex", domain="globex.example", sdr_id=sdr, motion="M2")
    no_show = await _meeting(db_session, account, at=_earlier_this_month(3), status="no_show")
    director = await _meeting(db_session, account, at=_earlier_this_month(2))
    vp = await _meeting(db_session, account, at=_earlier_this_month(1))
    later = await _meeting(db_session, account, at=days_ago(0))

    assert (await api.get(f"/api/v2/plan/meetings/{no_show}", headers=bearer(admin))).json()["first_meeting"]["status"] == "no_show"
    no = await api.put(f"/api/v2/plan/meetings/{director}", json={"outcome": "not_qualified", "note": "Director only"}, headers=bearer(admin))
    assert no.status_code == 200 and no.json()["points"] == 0
    assert (await api.get(f"/api/v2/plan/meetings/{vp}", headers=bearer(admin))).json()["first_meeting"]["status"] == "waiting"
    # The next meeting isn't a first meeting while this one waits.
    assert (await api.get(f"/api/v2/plan/meetings/{later}", headers=bearer(admin))).json()["first_meeting"] is None
    yes = await api.put(f"/api/v2/plan/meetings/{vp}", json={"outcome": "qualified", "motion": "M2", "checks": ALL_CHECKS}, headers=bearer(admin))
    assert yes.json()["points"] == 1
    # Qualified: the account's other meetings in the next six months earn nothing.
    assert (await api.get(f"/api/v2/plan/meetings/{later}", headers=bearer(admin))).json()["first_meeting"] is None
    card = (await api.get(f"/api/v2/plan/people/{sdr}", headers=bearer(admin))).json()
    assert card["sdr"]["points"] == 1


async def test_a_poc_counts_an_unmarked_meeting_a_marketing_lead_earns_nothing_and_an_unmarked_one_lapses(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    sdr = await make_user(db_session, role="sdr")
    await _on_plan(api, admin, (sdr, "sdr", None))
    poc_account = await make_account(db_session, name="Initech", domain="initech.example", sdr_id=sdr, motion="M1")
    poc_deal = await make_deal(db_session, poc_account, stage="demo_done", sdr_id=sdr)
    poc_meeting = await _meeting(db_session, poc_account, poc_deal, at=days_ago(2))
    await insert_row(db_session, "deal_stage_history", deal_id=poc_deal, from_stage="demo_done", to_stage="poc_agreed", changed_at=days_ago(1))
    inbound_account = await make_account(db_session, name="Hooli", domain="hooli.example", sdr_id=sdr, motion="M1")
    inbound_deal = await make_deal(db_session, inbound_account, is_marketing_lead=True, sdr_id=sdr)
    inbound = await _meeting(db_session, inbound_account, inbound_deal)
    old_account = await make_account(db_session, name="Umbrella", domain="umbrella.example", sdr_id=sdr, motion="M1")
    first_of_plan = date(2026, 10, 1)
    stale = await _meeting(db_session, old_account, at=datetime.combine(max(first_of_plan, date.today() - timedelta(days=20)), datetime.min.time()))

    poc = (await api.get(f"/api/v2/plan/meetings/{poc_meeting}", headers=bearer(admin))).json()["first_meeting"]
    assert (poc["status"], poc["points"], poc["counted"]) == ("converted", 2, True)
    lead = (await api.get(f"/api/v2/plan/meetings/{inbound}", headers=bearer(admin))).json()["first_meeting"]
    assert (lead["inbound"], lead["counted"]) == (True, False)
    if add_business_days(date.today() - timedelta(days=20), 5) < date.today():
        assert (await api.get(f"/api/v2/plan/meetings/{stale}", headers=bearer(admin))).json()["first_meeting"]["status"] == "lapsed"


async def test_an_ae_is_measured_on_first_year_acv_won_and_ramp_and_founder_deals_are_respected(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    ae = await make_user(db_session, role="ae")
    new_ae = await make_user(db_session, role="ae")
    await _on_plan(api, admin, (ae, "ae", None), (new_ae, "ae", date.today().replace(day=1).isoformat()))
    account = await make_account(db_session, name="Stark", domain="stark.example", assigned_to_id=ae)
    today = date.today()
    await make_deal(db_session, account, name="Stark - Beacon", stage="closed_won", assigned_to_id=ae, value=300000, currency_code="USD", close_date=today)
    await make_deal(db_session, account, name="Stark UK", stage="closed_won", assigned_to_id=ae, value=500000, first_year_acv=100000, currency_code="GBP",
                    close_date=today)  # fmt: skip
    await make_deal(db_session, account, name="Stark founder", stage="closed_won", assigned_to_id=ae, value=900000, founder_role="closed", close_date=today)
    await make_deal(db_session, account, name="Stark pipeline", stage="poc_wip", assigned_to_id=ae, value=500000, currency_code="USD")

    card = (await api.get(f"/api/v2/plan/people/{ae}", headers=bearer(admin))).json()["ae"]
    assert card["year_booked"] == 300000 + 127000  # the GBP deal counts at its first-year ACV; the founder-closed one doesn't count
    assert card["quarter_quota"] == 250000  # the owner's quota for Oct to Dec 2026, from the quotas table
    assert card["year_label"] == fiscal_year_of(today, 4).label
    assert next(m for m in card["pipeline"] if m["key"] == "open_qualified")["value"] == 500000
    ramping = (await api.get(f"/api/v2/plan/people/{new_ae}", headers=bearer(admin))).json()["ae"]
    assert ramping["quarter_quota"] == 0 and ramping["ramp"].startswith("Month 1 of ramp")


async def test_only_admins_and_the_sales_head_change_the_plan_or_see_the_team(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    ae = token_for(await make_user(db_session, role="ae"), "ae")
    view = (await api.get("/api/v2/plan/settings", headers=bearer(admin))).json()
    assert view["can_edit"] is True and view["settings"]["sdr"]["monthly_points"] == 15
    assert view["settings"]["sdr"]["activity"] == {"accounts_scored": 200, "touches": 1200, "dials": 800, "qualified_meetings": 10}
    assert (await api.get("/api/v2/plan/settings", headers=bearer(ae))).json()["can_edit"] is False
    changed = {**view["settings"], "sdr": {**view["settings"]["sdr"], "monthly_points": 16}}
    body = {"settings": changed, "effective_from": (date.today() - timedelta(days=1)).isoformat(), "note": "Q4 bump"}
    assert (await api.put("/api/v2/plan/settings", json=body, headers=bearer(ae))).status_code == 403
    saved = await api.put("/api/v2/plan/settings", json=body, headers=bearer(admin))
    assert saved.status_code == 200 and saved.json()["settings"]["sdr"]["monthly_points"] == 16
    assert saved.json()["version"]["note"] == "Q4 bump" and len(saved.json()["versions"]) == 2
    assert (await api.get("/api/v2/plan/team", headers=bearer(ae))).status_code == 403
    assert (await api.get("/api/v2/plan/team", headers=bearer(admin))).status_code == 200
    bad = {**body, "settings": {**changed, "qualify_cutoff_days": 1}}
    assert (await api.put("/api/v2/plan/settings", json=bad, headers=bearer(admin))).status_code == 422


async def test_zippy_reads_your_own_plan_and_only_managers_read_someone_elses(api, db_session):
    import uuid as _uuid

    from gtm.modules.assistant.plan_reads import PlanParams, get_plan
    from gtm.modules.assistant.toolkit import ToolContext
    from gtm.platform.auth import Actor

    admin = token_for(await make_user(db_session, role="admin"), "admin")
    sdr = await make_user(db_session, role="sdr", name="Mahesh Rao")
    ae = await make_user(db_session, role="ae", name="Sandeep Sinha")
    await _on_plan(api, admin, (sdr, "sdr", None), (ae, "ae", None))

    def context(user, role, capabilities=frozenset()):
        return ToolContext(session=db_session, actor=Actor(user_id=user, email="x@beacon.test", name="X", role=role, capabilities=capabilities),
                           tz="UTC", thread_id=_uuid.uuid4())  # fmt: skip

    mine = await get_plan(context(sdr, "sdr"), PlanParams())
    assert mine["measured_as"] == "sdr" and mine["sdr"]["quota"] == 15 and mine["plan"]["points_per_motion"] == {"M1": 2, "M2": 1, "M4": 1}
    assert "error" in await get_plan(context(sdr, "sdr"), PlanParams(person="Sandeep"))
    theirs = await get_plan(context(ae, "admin"), PlanParams(person="sandeep"))
    assert theirs["person"] == "Sandeep Sinha" and theirs["ae"]["year"]["quota_usd"] == 280000 + 350000 + 250000 + 280000


async def test_an_ae_sets_first_year_acv_only_on_an_open_deal_and_never_above_its_value(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    ae_id = await make_user(db_session, role="ae")
    ae = token_for(ae_id, "ae")
    account = await make_account(db_session, name="Wayne", domain="wayne.example", assigned_to_id=ae_id)
    open_deal = await make_deal(db_session, account, stage="poc_wip", assigned_to_id=ae_id, value=300000)
    won = await make_deal(db_session, account, name="Wayne won", stage="closed_won", assigned_to_id=ae_id, value=300000)
    credit = "/api/v2/plan/deals/{}/credit"
    assert (await api.put(credit.format(open_deal), json={"first_year_acv": 100000}, headers=bearer(ae))).status_code == 200
    assert (await api.put(credit.format(open_deal), json={"first_year_acv": 900000}, headers=bearer(ae))).status_code == 422
    assert (await api.put(credit.format(won), json={"first_year_acv": 250000}, headers=bearer(ae))).status_code == 403
    assert (await api.put(credit.format(won), json={"first_year_acv": 250000}, headers=bearer(admin))).status_code == 200
    assert (await api.put(credit.format(open_deal), json={"first_year_acv": 100000, "founder_role": "closed"}, headers=bearer(ae))).status_code == 403


async def test_closed_won_asks_for_the_first_year_acv_and_the_plan_counts_what_the_move_recorded(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    ae_id = await make_user(db_session, role="ae")
    ae = token_for(ae_id, "ae")
    await _on_plan(api, admin, (ae_id, "ae", None))
    account = await make_account(db_session, name="Ollivanders", domain="ollivanders.example", assigned_to_id=ae_id)
    deal = await make_deal(db_session, account, stage="commercial_negotiation", assigned_to_id=ae_id, value=900000, currency_code="USD", founder_role="sourced",
                           close_date=date.today())  # fmt: skip
    no_value = await make_deal(db_session, account, name="No value yet", stage="commercial_negotiation", assigned_to_id=ae_id)
    rules = (await api.get("/api/v2/deals/options", headers=bearer(ae))).json()["stage_rules"]
    assert next(r for r in rules if r["value"] == "closed_won")["flags"]["requires_first_year_acv"] is True

    # The move sends only the ACV, before the deal is won: the CEO's part the Head of Sales set stays as it is.
    credit = "/api/v2/plan/deals/{}/credit"
    saved = await api.put(credit.format(deal), json={"first_year_acv": 300000}, headers=bearer(ae))
    assert saved.status_code == 200 and saved.json() == {"first_year_acv": 300000, "founder_role": "sourced"}
    refused = await api.put(credit.format(no_value), json={"first_year_acv": 100000}, headers=bearer(ae))
    assert refused.status_code == 422 and "value first" in refused.text

    await db_session.execute(text("UPDATE deals SET stage = 'closed_won' WHERE id = :id"), {"id": deal})
    card = (await api.get("/api/v2/plan/me", headers=bearer(ae))).json()["ae"]
    assert card["year_booked"] == 300000 and [w["acv_usd"] for w in card["won"]] == [300000]


async def test_scorecard_alerts_only_go_to_people_who_may_see_every_scorecard(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    sdr = await make_user(db_session, role="sdr", name="Jacob")
    john = await make_user(db_session, role="admin", name="John")
    pace = {"from_day": 10, "pace_line": 70}
    rule = "/api/v2/alerts/rules/sdr_behind_pace"
    refused = await api.put(rule, json={"enabled": True, "settings": {**pace, "notify": [str(sdr)]}}, headers=bearer(admin))
    assert refused.status_code == 422 and "Jacob" in refused.text
    assert (await api.put(rule, json={"enabled": True, "settings": {**pace, "notify": [str(john)]}}, headers=bearer(admin))).status_code == 200


async def test_research_queued_to_the_worker_counts_for_whoever_asked_even_when_the_score_holds(gtm_database_url, monkeypatch):
    import app.services.icp_intelligence as research
    import app.tasks.enrichment as worker

    # Real commits, as the worker makes them (not the rolled-back test transaction); the rows go at the end.
    engine = create_async_engine(gtm_database_url, poolclass=NullPool)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with sessions() as setup:
        sdr = await make_user(setup, role="sdr")
        asked = await make_account(setup, name="Researched on request", icp_score=60, icp_tier="warm")
        scheduled = await make_account(setup, name="Researched by a schedule")
        await setup.commit()

    async def finish_research(company_id, session):  # what the research writes when the score comes out the same
        await session.execute(text("UPDATE companies SET enriched_at = now() WHERE id = :id"), {"id": company_id})
        await session.commit()

    def worker_session():  # the worker's own engine, on the test database
        worker_engine = create_async_engine(gtm_database_url, poolclass=NullPool)
        return worker_engine, async_sessionmaker(worker_engine, class_=AsyncSession, expire_on_commit=False)

    monkeypatch.setattr(research, "research_company_and_update_free", finish_research)
    monkeypatch.setattr(worker, "_make_session", worker_session)
    start = datetime.now(UTC).replace(tzinfo=None) - timedelta(hours=1)
    try:
        await worker._async_icp_research_free(asked, requested_by=str(sdr))
        await worker._async_icp_research_free(scheduled)

        async with sessions() as check:
            actors = dict((await check.execute(text("SELECT row_id, actor_id FROM audit_log WHERE action = 'update' AND row_id IN (:a, :b)"),
                                               {"a": asked, "b": scheduled})).all())  # fmt: skip
            counted = await activity.load(check, start, start + timedelta(hours=2))
        # Credited to the SDR who asked; a run nobody asked for (a schedule) is nobody's.
        assert actors == {asked: sdr, scheduled: None} and counted.accounts_scored[sdr] == 1
    finally:
        async with sessions() as cleanup:
            for account in (asked, scheduled):
                batch = await cleanup.scalar(text("SELECT sourcing_batch_id FROM companies WHERE id = :id"), {"id": account})
                await cleanup.execute(text("DELETE FROM audit_log WHERE row_id = :id"), {"id": account})
                await cleanup.execute(text("DELETE FROM companies WHERE id = :id"), {"id": account})
                await cleanup.execute(text("DELETE FROM sourcing_batches WHERE id = :id"), {"id": batch})
            await cleanup.execute(text("DELETE FROM users WHERE id = :id"), {"id": sdr})
            await cleanup.commit()
        await engine.dispose()


async def test_quotas_come_from_the_table_a_persons_row_beats_ramp_and_the_role_row_and_only_managers_edit_it(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    ae = await make_user(db_session, role="ae", name="Old hand")
    new_ae = await make_user(db_session, role="ae", name="Newcomer")
    await _on_plan(api, admin, (ae, "ae", "2025-01-01"), (new_ae, "ae", "2026-10-01"))
    start, on = "2026-10-01", "?on=2026-11-12"  # the quarter the owner's $250K applies to
    ae_token = token_for(ae, "ae")

    def card(who):
        return api.get(f"/api/v2/plan/people/{who}{on}", headers=bearer(admin))

    assert (await api.put("/api/v2/plan/quotas", json={"kind": "ae_closure", "period_start": start, "amount": 1}, headers=bearer(ae_token))).status_code == 403
    assert (await api.put("/api/v2/plan/quotas", json={"kind": "ae_closure", "period_start": "2026-11-05", "amount": 1}, headers=bearer(admin))).status_code == 422
    seeded = (await card(ae)).json()["ae"]
    assert seeded["quarter_quota"] == 250000 and seeded["period"] == "quarter"  # the seeded Oct to Dec 2026 row
    assert seeded["next_quarter_quota"] == 280000 and seeded["pipeline_needed"] == 840000  # Jan to Mar 2027, three times over

    assert (await api.put("/api/v2/plan/quotas", json={"kind": "ae_closure", "period_start": start, "amount": 300000}, headers=bearer(admin))).status_code == 200
    assert (await card(ae)).json()["ae"]["quarter_quota"] == 300000
    assert (await card(new_ae)).json()["ae"]["quarter_quota"] == 0  # ramp beats the role's row
    await api.put("/api/v2/plan/quotas", json={"kind": "ae_closure", "period_start": start, "user_id": str(new_ae), "amount": 90000}, headers=bearer(admin))
    assert (await card(new_ae)).json()["ae"]["quarter_quota"] == 90000  # their own row beats ramp
    await api.put("/api/v2/plan/quotas", json={"kind": "ae_closure", "period_start": start, "amount": None}, headers=bearer(admin))
    assert (await card(ae)).json()["ae"]["quarter_quota"] == 350000  # cleared: the plan's default list for the third quarter of an April year


async def test_a_sdr_can_be_shown_by_the_month_or_the_quarter_and_start_dates_are_asked_for_when_missing(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    sdr = await make_user(db_session, role="sdr", name="Month")
    undated = await make_user(db_session, role="sdr", name="Undated")
    await _on_plan(api, admin, (sdr, "sdr", "2025-01-01"), (undated, "sdr", None))
    month = (await api.get(f"/api/v2/plan/people/{sdr}", headers=bearer(admin))).json()
    quarter = (await api.get(f"/api/v2/plan/people/{sdr}?period=quarter", headers=bearer(admin))).json()
    targets = {m["key"]: m["target"] for m in month["sdr"]["activity"]}
    assert month["sdr"]["period"] == "month" and quarter["sdr"]["period"] == "quarter"
    assert {m["key"]: m["target"] for m in quarter["sdr"]["activity"]} == {key: target * 3 for key, target in targets.items()}
    assert month["start_date_needed"] is False
    assert (await api.get(f"/api/v2/plan/people/{undated}", headers=bearer(admin))).json()["start_date_needed"] is True
    await api.put("/api/v2/plan/quotas", json={"kind": "sdr_points", "period_start": date.today().replace(day=1).isoformat(), "user_id": str(sdr), "amount": 12}, headers=bearer(admin))
    assert (await api.get(f"/api/v2/plan/people/{sdr}", headers=bearer(admin))).json()["sdr"]["quota"] == 12


async def test_an_ae_marks_an_roi_review_and_the_target_is_measured_only_once_one_is_recorded_and_the_motion_is_suggested(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    ae = await make_user(db_session, role="ae", name="Reviewer")
    other = token_for(await make_user(db_session, role="ae"), "ae")
    await _on_plan(api, admin, (ae, "ae", "2025-01-01"))
    account = await make_account(db_session, name="Roi Co", domain="roico.example", assigned_to_id=ae)
    await db_session.execute(text("UPDATE companies SET icp_motion = 'M2' WHERE id = :i"), {"i": account})
    deal = await make_deal(db_session, account, assigned_to_id=ae)
    first, later = await _meeting(db_session, account, deal), await _meeting(db_session, account, deal, title="Review of the numbers")
    await db_session.commit()
    mine = bearer(token_for(ae, "ae"))

    roi = lambda who: next(m for m in who["ae"]["activity"] if m["key"] == "roi_reviews")  # noqa: E731
    before = (await api.get(f"/api/v2/plan/people/{ae}", headers=bearer(admin))).json()
    assert roi(before)["tracked"] is False  # nobody has recorded one, so "0 of 3" would be a guess
    assert (await api.get(f"/api/v2/plan/meetings/{first}", headers=mine)).json()["suggested_motion"] == "M2"

    url = f"/api/v2/plan/meetings/{later}/roi-review"
    assert (await api.put(url, json={"roi_review": True}, headers=bearer(other))).status_code == 403
    assert (await api.put(url, json={"roi_review": True}, headers=mine)).status_code == 200
    after = (await api.get(f"/api/v2/plan/people/{ae}", headers=bearer(admin))).json()
    assert roi(after)["tracked"] is True and roi(after)["value"] == 1
    assert any(m["id"] == later and m["roi_review"] for m in after["ae"]["held"])
    assert (await api.put(url, json={"roi_review": False}, headers=mine)).status_code == 200
    assert roi((await api.get(f"/api/v2/plan/people/{ae}", headers=bearer(admin))).json())["value"] == 0


async def test_accounts_scored_is_not_recorded_yet_until_the_crm_records_someone_scoring_and_stays_out_of_the_gate(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    sdr = await make_user(db_session, role="sdr", name="Scorer")
    await _on_plan(api, admin, (sdr, "sdr", "2025-01-01"))
    card = (await api.get(f"/api/v2/plan/people/{sdr}", headers=bearer(admin))).json()["sdr"]
    scored = next(m for m in card["activity"] if m["key"] == "accounts_scored")
    assert scored["tracked"] is False  # nothing writes it today: not shown as 0 of 200
