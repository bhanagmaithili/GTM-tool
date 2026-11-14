"""Partner parity (bundle E3), over HTTP with ``X-Workspace: partner``: the Prospects text filters (Designation contains / exact) and the rep's work time
zone; and the email check with no cap, on a Partnerships campaign. Sales rows never show in the partner lists and the Sales lists are unchanged."""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from sqlalchemy import select, text

from gtm.modules.outreach import capacity, drafter
from gtm.modules.prospect_runs import email_check
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine
from gtm.modules.sequences.manage import _store
from gtm.modules.sequences.models import RunRecord
from gtm.modules.sourcing.models import StudioRunRecord
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_account, token_for
from tests.gtm.partner_parity import partner_rep, partner_side
from tests.gtm.sourcing_helpers import FakeStudio, wire_agents
from tests.gtm.test_gtm_email_check import NOW, check
from tests.gtm.test_gtm_outreach import draft_of, email_step, enrolled, person, rep_actor, sequence_with
from tests.gtm.test_gtm_partner_outreach import _partner_company
from tests.gtm.test_work_timezone import EARLY, KOLKATA, LOS_ANGELES, set_zone

PARTNER = {workspace.HEADER: "partner"}


async def _titled(session, rep, company, name: str, title: str | None, **fields) -> str:
    who = await person(session, rep, company, name, assigned_to_id=fields.pop("assigned_to_id", None), **fields)
    (await session.get(ProspectRecord, who)).title = title
    return str(who)


async def test_designation_filters_on_the_partner_prospects_page_narrow_partner_people_and_never_show_sales(api, db_session):
    shahruk, sales_rep = await partner_rep(db_session), await rep_actor(db_session)
    partner = await _partner_company(db_session, "Infosys", ae=shahruk.user_id)
    sales = await make_account(db_session, name="Acme", domain="acme-desig.com", assigned_to_id=sales_rep.user_id)
    ann = await _titled(db_session, sales_rep, partner, "Ann", "Vice President, Sales")
    bo = await _titled(db_session, sales_rep, partner, "Bo", "SVP Sales")
    di = await _titled(db_session, sales_rep, partner, "Di", "Director of Sales")
    sam = await _titled(db_session, sales_rep, sales, "Sam", "VP Sales", assigned_to_id=sales_rep.user_id)  # a Sales VP: must not appear in Partnerships
    await db_session.commit()
    headers = {**bearer(token_for(shahruk.user_id, "ae")), **PARTNER}

    async def found(**params):
        response = await api.get("/api/v2/prospects", params={"origin": "all", "limit": 50, **params}, headers=headers)
        assert response.status_code == 200, response.text
        return {row["id"] for row in response.json()["items"]}

    assert await found() == {ann, bo, di}
    assert await found(designation_contains="vice president") == {ann, bo}  # VP and SVP read as vice president, Sales' Sam is not listed
    assert await found(designation="director of sales") == {di}
    assert await found(designation_contains="sales vice") == {ann, bo}
    sales_headers = bearer(token_for(sales_rep.user_id, "ae"))  # Sales, unchanged
    in_sales = (await api.get("/api/v2/prospects", params={"origin": "all", "limit": 50, "designation_contains": "vice president"}, headers=sales_headers)).json()
    assert {row["id"] for row in in_sales["items"]} == {sam}


@pytest.mark.xfail(strict=True, reason="DEFECT (audit row 17): the title pick-list /prospects/designations is not workspace scoped, so a partner call lists Sales titles; no UI calls it any more")
async def test_the_title_pick_list_under_the_partner_header_lists_only_partner_titles(api, db_session):
    shahruk, sales_rep = await partner_rep(db_session), await rep_actor(db_session)
    partner = await _partner_company(db_session, "Infosys", ae=shahruk.user_id)
    sales = await make_account(db_session, name="Acme", domain="acme-pick.com", assigned_to_id=sales_rep.user_id)
    await _titled(db_session, sales_rep, partner, "Ann", "Partner Alliance Lead")
    await _titled(db_session, sales_rep, sales, "Sam", "Chief Sales Wizard", assigned_to_id=sales_rep.user_id)
    await db_session.commit()
    listed = (await api.get("/api/v2/prospects/designations", headers={**bearer(token_for(shahruk.user_id, "ae")), **PARTNER})).json()
    assert {row["title"] for row in listed} == {"Partner Alliance Lead"}


async def test_the_work_time_zone_saves_under_the_partner_header_and_moves_the_partner_batch_and_room(api, db_session):
    rep = await partner_rep(db_session)
    headers = {**bearer(token_for(rep.user_id, "ae")), **PARTNER}
    first = (await api.get("/api/v2/me/work-timezone", headers=headers)).json()
    assert first["work_timezone"] is None and "America/Chicago" in [o["name"] for o in first["friendly"]]
    assert (await api.put("/api/v2/me/work-timezone", json={"work_timezone": KOLKATA}, headers=headers)).json()["work_timezone"] == KOLKATA
    assert (await api.put("/api/v2/me/work-timezone", json={"work_timezone": "Mars/Olympus"}, headers=headers)).status_code == 422
    assert (await api.get("/api/v2/me/work-timezone", headers=bearer(token_for(rep.user_id, "ae")))).json()["work_timezone"] == KOLKATA  # one setting for both workspaces
    assert (await api.put("/api/v2/me/work-timezone", json={"work_timezone": None}, headers=headers)).json()["work_timezone"] is None


async def _partner_draft(session, rep, name: str, zone: str | None, due: datetime):
    side = await partner_side(session, rep, name, steps=[email_step()])
    draft = await draft_of(session, side.contact)
    (await session.get(RunRecord, draft.run_id)).due_at = due
    await set_zone(session, rep, zone)
    await session.flush()
    return draft


async def test_a_partner_reps_nightly_batch_follows_their_own_zone(db_session):
    await wire_agents(db_session, "partner.outreach_drafter")
    due = EARLY + timedelta(hours=20)
    kolkata = await _partner_draft(db_session, await partner_rep(db_session), "Kay", KOLKATA, due)
    angeles = await _partner_draft(db_session, await partner_rep(db_session), "Lou", LOS_ANGELES, due)
    assert (kolkata.workspace, angeles.workspace) == ("partner", "partner")
    assert await drafter.plan(db_session, EARLY, allowed=True) == 1  # only Kolkata's morning has begun
    await db_session.refresh(kolkata), await db_session.refresh(angeles)
    assert kolkata.drafting_run_id is not None and angeles.drafting_run_id is None
    assert await drafter.plan(db_session, EARLY + timedelta(hours=1), allowed=True) == 1  # 01:30 in Los Angeles


async def test_a_partner_reps_room_turns_over_at_midnight_in_their_zone(db_session):
    rep = await partner_rep(db_session)
    side = await partner_side(db_session, rep, "Dana", steps=[email_step()])
    side.enrollment.enrolled_at = datetime(2030, 1, 7, 17, 0)
    await db_session.flush()
    conf, evening = await engine.settings(db_session), datetime(2030, 1, 7, 22, 0)
    assert (await capacity.day_numbers(db_session, rep.user_id, conf, evening))[2] == 1
    await set_zone(db_session, rep, KOLKATA)
    assert (await capacity.day_numbers(db_session, rep.user_id, conf, evening))[2] == 0


async def _partner_prospect(session, rep, email: str = "dana@globex.com"):
    await wire_agents(session, "prospecting.fix")
    side = await partner_side(session, rep, "Dana", steps=[email_step()], email=email, grade="B")
    return side, await session.get(ProspectRecord, side.contact)


async def test_there_is_no_daily_limit_on_email_checks_for_a_partner_reps_people(db_session):
    rep = await partner_rep(db_session)
    side, found = await _partner_prospect(db_session, rep)
    await _store(db_session, rep, {"outreach": {"email_checks_per_day": 1}})  # a stored limit from before is ignored
    await check(db_session, FakeStudio(), rep, found)
    for index in range(3):
        other = await person(db_session, rep, side.company, f"Sam{index}", assigned_to_id=None)
        assert await email_check.start(db_session, rep, other, NOW) is not None


async def test_validate_flagged_on_a_partner_campaign_checks_everyone_in_batches_of_50_and_lists_only_that_campaign(db_session):
    rep = await partner_rep(db_session)
    side, found = await _partner_prospect(db_session, rep)
    for n in range(email_check.BATCH + 1):
        await enrolled(db_session, rep, side.sequence, await person(db_session, rep, side.company, f"Sam{n}", assigned_to_id=None, email=f"sam{n}@globex.com"))
    await _store(db_session, rep, {"outreach": {"email_checks_per_day": 1}})
    stranger = await partner_rep(db_session)
    assert (await email_check.flagged(db_session, stranger, side.sequence, NOW)).total == 0  # someone else's people are not listed
    listed = await email_check.flagged(db_session, rep, side.sequence, NOW)
    assert listed.total == 52
    started = await email_check.check_flagged(db_session, rep, side.sequence, NOW)
    assert (started.started, started.batches) == (52, 2)
    queued = (await db_session.scalars(select(StudioRunRecord).where(StudioRunRecord.request["flagged_sequence"].astext == str(side.sequence)))).all()
    assert len(queued) == 52 and {run.job_slot for run in queued} == {"prospecting.fix"}
    assert (await email_check.flagged(db_session, rep, side.sequence, NOW)).total == 0
