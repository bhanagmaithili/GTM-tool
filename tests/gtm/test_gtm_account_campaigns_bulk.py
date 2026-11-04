"""Pause or skip the campaigns at several accounts in one go, from the Accounts list (P0, 4 Nov). Skip is the one-step skip."""
from __future__ import annotations

from sqlalchemy import select

from gtm.modules.outreach import account_campaigns
from gtm.modules.outreach.account_campaigns import PauseAccountsBody, SkipAccountsBody
from gtm.modules.outreach.pause_models import CampaignPauseRecord
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord
from tests.gtm.test_gtm_outreach import company_for, email_step, enrolled, now, person, rep_actor, sequence_with

WHY = "Both accounts are in a merger, so everything waits."


async def _runs(session, enrollment_id) -> list[tuple[int, str]]:
    rows = await session.scalars(select(RunRecord).where(RunRecord.enrollment_id == enrollment_id).order_by(RunRecord.step_number).execution_options(populate_existing=True))
    return [(run.step_number, run.status) for run in rows]


async def _scene(session):
    rep = await rep_actor(session)
    other = await rep_actor(session)
    sequence = await sequence_with(session, rep, [email_step(), email_step(2), email_step(2)])
    theirs = await sequence_with(session, other, [email_step(), email_step(2)], name="Theirs")
    mine = [await company_for(session, rep, name) for name in ("Acme", "Bolt")]
    elsewhere = await company_for(session, other, "Cove")
    people = [await person(session, rep, company, name) for company, name in zip(mine, ("Ann", "Bea"))]
    stranger = await person(session, other, elsewhere, "Cal")
    enrollments = [await enrolled(session, rep, sequence, contact) for contact in people]
    their_enrollment = await enrolled(session, other, theirs, stranger)
    return rep, mine, elsewhere, enrollments, their_enrollment


async def test_pause_every_campaign_at_the_picked_accounts_and_leave_what_isnt_yours(db_session):
    rep, mine, elsewhere, enrollments, theirs = await _scene(db_session)
    result = await account_campaigns.pause_accounts(db_session, rep, PauseAccountsBody(ids=[*mine, elsewhere], reason="account_on_hold", comment=WHY), now())
    assert (result.done, result.skipped, result.accounts) == (2, 1, 3)
    for enrollment in enrollments:
        await db_session.refresh(enrollment)
        assert enrollment.status == "paused"
    await db_session.refresh(theirs)
    assert theirs.status == "active"
    assert len((await db_session.scalars(select(CampaignPauseRecord))).all()) == 2


async def test_skip_counts_first_then_skips_only_the_current_step(db_session):
    rep, mine, elsewhere, enrollments, theirs = await _scene(db_session)
    ids, their_id = [enrollment.id for enrollment in enrollments], theirs.id
    before = [await _runs(db_session, enrollment) for enrollment in ids]

    counted = await account_campaigns.skip_accounts(db_session, rep, SkipAccountsBody(ids=[*mine, elsewhere], dry_run=True))
    assert (counted.done, counted.skipped, counted.accounts) == (2, 1, 3)
    assert [await _runs(db_session, enrollment) for enrollment in ids] == before

    done = await account_campaigns.skip_accounts(db_session, rep, SkipAccountsBody(ids=[*mine, elsewhere]))
    assert (done.done, done.skipped) == (2, 1)
    for enrollment in ids:
        runs = await _runs(db_session, enrollment)
        assert runs[0][1] == "skipped" and runs[1][0] == 2 and runs[1][1] not in ("skipped", "done")
        assert (await db_session.get(EnrollmentRecord, enrollment, populate_existing=True)).status == "active"
    assert all(status != "skipped" for _, status in await _runs(db_session, their_id))


async def test_the_routes(db_session, api):
    from tests.gtm.factories import bearer, token_for

    rep, mine, _, _, _ = await _scene(db_session)
    headers = bearer(token_for(rep.user_id, "ae"))
    counted = await api.post("/api/v2/outreach/accounts/skip-step", json={"ids": [str(mine[0])], "dry_run": True}, headers=headers)
    assert counted.status_code == 200 and counted.json()["done"] == 1, counted.text
    paused = await api.post("/api/v2/outreach/accounts/pause-all", json={"ids": [str(mine[0])], "reason": "account_on_hold", "comment": WHY}, headers=headers)
    assert paused.status_code == 200 and paused.json()["done"] == 1, paused.text
    assert (await api.post("/api/v2/outreach/accounts/pause-all", json={"ids": [], "reason": "account_on_hold", "comment": WHY}, headers=headers)).status_code == 422
