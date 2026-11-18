"""Pause account when no campaign is running (Rakesh, 6 Nov 2026, Jacob's request): it holds the account for that rep instead of refusing."""
from __future__ import annotations

from datetime import date, timedelta

import pytest
from sqlalchemy import select

from gtm.modules.outreach import campaign, holds, page, pause_review
from gtm.modules.outreach import settings as outreach_settings
from gtm.modules.outreach.pause_models import AccountHoldRecord
from gtm.modules.outreach.pause_review_schemas import PauseReviewBody
from gtm.modules.sequences import enroll as enroll_module
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.modules.sequences.schemas import EnrollIn
from gtm.modules.sourcing.models import SourcingAccountRecord
from gtm.platform.errors import Forbidden, NotFound
from tests.gtm.test_gtm_outreach import admin_actor, company_for, email_step, now, person, rep_actor, sequence_with

WHY = "Waiting on their budget cycle, so nothing new for now."


async def _setup(session):
    ae, sdr = await rep_actor(session, "ae"), await rep_actor(session, "sdr")
    sequence = await sequence_with(session, ae, [email_step()], name="Outbound")
    company = await company_for(session, ae, name="Hold Co")
    one = await person(session, ae, company, "Dana", sdr_id=sdr.user_id)
    return ae, sdr, sequence, company, one


def _body(company, **fields):
    return PauseReviewBody(reason="account_on_hold", comment=WHY, scope="account", company_ids=[company], **fields)


async def _check(session, actor, sequence, one):
    [found] = await enroll_module.check(session, actor, sequence, [one])
    return found


async def test_pause_account_with_nothing_running_holds_it_for_that_rep_and_is_reviewed(db_session):
    ae, sdr, sequence, company, one = await _setup(db_session)
    result = await pause_review.pause(db_session, ae, _body(company, resume_on=date.today() + timedelta(days=30)), now())
    assert (result.paused, result.held, result.skipped, result.review_status) == (0, 1, [], "pending")
    [hold] = (await db_session.scalars(select(AccountHoldRecord))).all()
    assert (hold.company_id, hold.rep_user_id, hold.reason, hold.comment, hold.resume_on) == (company, ae.user_id, "account_on_hold", WHY, date.today() + timedelta(days=30))
    # An admin's own hold is approved by themselves, as with any pause.
    admin = await admin_actor(db_session)
    other = await company_for(db_session, admin, name="Admin Co")
    assert (await pause_review.pause(db_session, admin, _body(other), now())).review_status == "approved"


async def test_the_hold_stops_new_campaigns_for_every_rep_who_works_the_account(db_session):
    ae, sdr, sequence, company, one = await _setup(db_session)
    await pause_review.pause(db_session, ae, _body(company), now())
    held = await _check(db_session, ae, sequence, one)
    assert (held.ok, held.blockers, held.can_override) == (False, [], False)
    assert held.reason == "Hold Co is on hold for you: Account on hold. Resume it on Review & send to add people."
    # Held for everyone at the account (10 Nov 2026): the SDR can't start a campaign there either, and is told who resumes it.
    blocked = await _check(db_session, sdr, sequence, one)
    assert blocked.ok is False and blocked.reason == "Hold Co is on hold: Account on hold. The rep who put it on hold, or an admin, resumes it."
    assert (await enroll_module.enroll(db_session, ae, sequence, EnrollIn(prospect_ids=[one]))).enrolled == 0


async def test_the_rep_resumes_it_and_so_does_an_admin_but_not_someone_else(db_session):
    ae, sdr, sequence, company, one = await _setup(db_session)
    await pause_review.pause(db_session, ae, _body(company), now())
    [hold] = (await db_session.scalars(select(AccountHoldRecord))).all()
    with pytest.raises(Forbidden):
        await holds.resume(db_session, sdr, hold.id, "Back on", now())
    await holds.resume(db_session, ae, hold.id, "Their budget came through", now())
    assert (await _check(db_session, ae, sequence, one)).ok is True
    with pytest.raises(NotFound):
        await holds.resume(db_session, await admin_actor(db_session), hold.id, "Again", now())


async def test_it_lifts_itself_on_the_resume_date(db_session):
    ae, _, sequence, company, one = await _setup(db_session)
    await pause_review.pause(db_session, ae, _body(company, resume_on=date.today() + timedelta(days=1)), now())
    assert (await _check(db_session, ae, sequence, one)).ok is False
    [hold] = (await db_session.scalars(select(AccountHoldRecord))).all()
    hold.resume_on = date.today() - timedelta(days=1)
    await db_session.flush()
    assert (await _check(db_session, ae, sequence, one)).ok is True


async def test_pausing_again_while_held_says_so_and_a_running_campaign_still_pauses_as_before(db_session):
    ae, _, sequence, company, one = await _setup(db_session)
    await pause_review.pause(db_session, ae, _body(company), now())
    from gtm.platform.errors import Unprocessable

    with pytest.raises(Unprocessable, match="already on hold"):
        await pause_review.pause(db_session, ae, _body(company), now())
    # A campaign running at another account: it is paused, and the account is held too, so nothing new starts there for anyone.
    other = await company_for(db_session, ae, name="Running Co")
    two = await person(db_session, ae, other, "Sam")
    await enroll_module.enroll(db_session, ae, sequence, EnrollIn(prospect_ids=[two]))
    result = await pause_review.pause(db_session, ae, _body(other), now())
    assert (result.paused, result.held) == (1, 1)
    assert len((await db_session.scalars(select(AccountHoldRecord))).all()) == 2


async def test_annie_sees_the_hold_in_pauses_to_review_and_a_send_back_lifts_it(db_session):
    ae, _, sequence, company, one = await _setup(db_session)
    # A rep's hold is pending; an admin's own is approved by themselves, so use a plain rep role here.
    rep = await rep_actor(db_session, "sdr")
    await pause_review.pause(db_session, rep, _body(company), now())
    admin = await admin_actor(db_session)
    [item] = await pause_review.to_review(db_session, admin)
    assert item.scope == "account" and item.accounts == ["Hold Co"] and item.people == [] and item.reason == "account_on_hold"
    await pause_review.send_back(db_session, admin, item.batch_id, "Not a reason to hold", now())
    [hold] = (await db_session.scalars(select(AccountHoldRecord).execution_options(populate_existing=True))).all()
    assert hold.review_status == "sent_back" and hold.resumed_at is not None
    assert (await pause_review.to_review(db_session, admin)) == []


async def test_annie_approving_it_keeps_it_held(db_session):
    ae, _, sequence, company, one = await _setup(db_session)
    rep = await rep_actor(db_session, "sdr")
    await pause_review.pause(db_session, rep, _body(company), now())
    admin = await admin_actor(db_session)
    [item] = await pause_review.to_review(db_session, admin)
    await pause_review.approve(db_session, admin, item.batch_id, None, now())
    [hold] = (await db_session.scalars(select(AccountHoldRecord).execution_options(populate_existing=True))).all()
    assert hold.review_status == "approved" and hold.resumed_at is None


async def test_the_page_lists_the_reps_holds_and_a_start_card_for_a_held_account_is_hidden(db_session):
    ae, _, sequence, company, one = await _setup(db_session)
    await outreach_settings.default_sequence(db_session, await admin_actor(db_session))
    row = SourcingAccountRecord(section="sales", motion="M1", domain="hold.example", company_name="Hold Co", status="assigned", company_id=company, assigned_ae_id=ae.user_id, research={}, research_history=[], routing_notes=[], review_loop_state="none")
    db_session.add(row)
    await db_session.flush()
    await campaign.on_assigned(db_session, row, now())
    assert [card.company_name for card in (await campaign.starts_for(db_session, ae, ae.user_id))[0]] == ["Hold Co"]
    await pause_review.pause(db_session, ae, _body(company), now())
    assert (await campaign.starts_for(db_session, ae, ae.user_id))[0] == []
    shown = await page.build(db_session, ae, None, "UTC", now())
    assert [(hold.company_name, hold.reason_label) for hold in shown.holds] == [("Hold Co", "Account on hold")]


async def test_a_queued_person_waits_while_the_account_is_held(db_session):
    ae, _, sequence, company, one = await _setup(db_session)
    await enroll_module.enroll(db_session, ae, sequence, EnrollIn(prospect_ids=[one]))
    enrollment = await db_session.scalar(select(EnrollmentRecord).where(EnrollmentRecord.contact_id == one))
    enrollment.status, enrollment.start_after = "queued", None
    await db_session.flush()
    # An enrollment that's already running is paused by Pause account; a queued one isn't "running", so the account is held and it waits.
    await pause_review.pause(db_session, ae, _body(company), now())
    assert await campaign.release_queued(db_session, now()) == 0
    await db_session.refresh(enrollment)
    assert enrollment.status == "queued"


async def test_monday_drafts_leave_a_held_account_alone(db_session):
    from gtm.modules.migration import monday_drafts, service
    from gtm.platform.auth import Actor
    from tests.gtm.test_gtm_migration_monday import NOW, _eligible, _enrolled, _ready_jobs, started

    await started(db_session)
    rep, ids, company = await _eligible(db_session, people=2)
    _, other_ids, _ = await _eligible(db_session, people=1, name="Free")
    await _ready_jobs(db_session)
    owner = Actor(user_id=rep, email="owner@beacon.li", name="Owner", role="sdr")
    await pause_review.pause(db_session, owner, _body(company), NOW)
    await monday_drafts.run_drafts(db_session, await service.settings_of(db_session), NOW)
    assert [await _enrolled(db_session, one) for one in ids] == [None, None]
    assert await _enrolled(db_session, other_ids[0]) is not None


async def test_pausing_a_running_account_pauses_every_campaign_there_and_holds_it_for_everyone(db_session):
    """10 Nov 2026 (Rakesh): once a rep pauses an account, every campaign of its prospects stops together and nothing new starts for any rep."""
    ae, sdr, sequence, company, one = await _setup(db_session)
    two = await person(db_session, ae, company, "Sam", sdr_id=sdr.user_id)
    await enroll_module.enroll(db_session, ae, sequence, EnrollIn(prospect_ids=[one]))
    await enroll_module.enroll(db_session, sdr, sequence, EnrollIn(prospect_ids=[two]))
    result = await pause_review.pause(db_session, ae, _body(company), now())
    assert (result.paused, result.held, result.skipped) == (2, 1, [])
    running = (await db_session.scalars(select(EnrollmentRecord).where(EnrollmentRecord.status == "active"))).all()
    assert running == []
    third = await person(db_session, ae, company, "Lee", sdr_id=sdr.user_id)
    assert (await _check(db_session, sdr, sequence, third)).ok is False
    assert (await _check(db_session, ae, sequence, third)).ok is False


async def test_the_account_page_reads_an_approved_hold_and_an_admin_resumes_it_from_there(api, db_session):
    """19 Nov 2026: once Annie approved a hold it showed nowhere, so nobody could see why the account took no one into a campaign, or lift it."""
    from tests.gtm.factories import bearer, token_for

    ae, sdr, sequence, company, one = await _setup(db_session)
    await pause_review.pause(db_session, sdr, _body(company), now())
    admin = await admin_actor(db_session)
    [item] = await pause_review.to_review(db_session, admin)
    await pause_review.approve(db_session, admin, item.batch_id, None, now())
    await db_session.commit()
    # Anyone who can open the account reads it, with who placed it: here the AE, who didn't.
    reads = await api.get("/api/v2/outreach/holds", params={"company_id": str(company)}, headers=bearer(token_for(ae.user_id, "ae")))
    assert reads.status_code == 200
    [shown] = reads.json()
    assert (shown["company_name"], shown["reason_label"], shown["comment"], shown["placed_by"], shown["review_status"]) == ("Hold Co", "Account on hold", WHY, "Ada Rep", "approved")
    # Reading it gives nobody a new right: the AE still can't lift the SDR's hold.
    refused = await api.post(f"/api/v2/outreach/holds/{shown['id']}/resume", json={"comment": "Back on"}, headers=bearer(token_for(ae.user_id, "ae")))
    assert refused.status_code == 403
    assert (await _check(db_session, ae, sequence, one)).ok is False
    lifted = await api.post(f"/api/v2/outreach/holds/{shown['id']}/resume", json={"comment": "Litify asked to start"}, headers=bearer(token_for(admin.user_id, "admin")))
    assert lifted.status_code == 204
    assert (await api.get("/api/v2/outreach/holds", params={"company_id": str(company)}, headers=bearer(token_for(admin.user_id, "admin")))).json() == []
    assert (await _check(db_session, ae, sequence, one)).ok is True


async def test_an_account_with_no_hold_or_a_lifted_one_reads_as_nothing(db_session):
    ae, _, sequence, company, one = await _setup(db_session)
    assert await holds.on_account(db_session, company, date.today()) == []
    await pause_review.pause(db_session, ae, _body(company, resume_on=date.today() + timedelta(days=1)), now())
    other = await company_for(db_session, ae, name="Other Co")
    assert [hold.company_name for hold in await holds.on_account(db_session, company, date.today())] == ["Hold Co"]
    assert await holds.on_account(db_session, other, date.today()) == []
    # Its resume date came: it is no longer in force, as the campaign check reads it.
    assert await holds.on_account(db_session, company, date.today() + timedelta(days=1)) == []


async def test_the_account_pages_hold_shows_only_in_a_workspace_that_works_the_account(db_session):
    """The same rule as the rep's own list (open_for): Partnerships reads nothing for a Sales account it doesn't work, and Sales nothing for a partner-only one."""
    from sqlalchemy import text

    from gtm.platform import workspace
    from tests.gtm.factories import make_account

    ae, _, sequence, company, one = await _setup(db_session)
    await pause_review.pause(db_session, ae, _body(company), now())
    partner_only = await make_account(db_session, name="Partner Co", domain="partnerco.example")
    await db_session.execute(text("INSERT INTO company_workspace (id, company_id, workspace, ae_id, created_at, updated_at) VALUES (gen_random_uuid(), :c, 'partner', :ae, now(), now())"), {"c": partner_only, "ae": ae.user_id})
    db_session.add(AccountHoldRecord(company_id=partner_only, rep_user_id=ae.user_id, reason="account_on_hold", comment=WHY, created_at=now(), review_status="approved"))
    await db_session.flush()

    async def names(where):
        workspace.scope(db_session, where)
        try:
            return [[hold.company_name for hold in await holds.on_account(db_session, account, date.today())] for account in (company, partner_only)]
        finally:
            workspace.scope(db_session, workspace.SALES)

    assert await names(workspace.SALES) == [["Hold Co"], []]
    assert await names(workspace.PARTNER) == [[], ["Partner Co"]]
