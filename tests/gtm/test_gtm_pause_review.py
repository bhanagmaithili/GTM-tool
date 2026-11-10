"""Annie's review of a rep's pause (Rakesh, 4 Nov 2026): paused at once, then approved (stays paused) or sent back (carries on,
with a bell for the rep). Admins and the Head of Sales review, by role; their own pauses are approved by themselves."""
from __future__ import annotations

import pytest
from sqlalchemy import select, text

from gtm.modules.outreach import pause_review, pauses
from gtm.modules.outreach.pause_models import AccountHoldRecord, CampaignPauseRecord
from gtm.modules.outreach.pause_review_schemas import PauseReviewBody
from gtm.modules.outreach.schemas import ResumeBody
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound, Unprocessable
from tests.gtm.factories import make_user
from tests.gtm.test_gtm_campaign_pause import WHY, body, scene
from tests.gtm.test_gtm_outreach import email_step, enrolled, now, person, sequence_with


async def _annie(session) -> Actor:
    user = await make_user(session, role="sales_head", name="Annie Head", email="annie.review@beacon.li")
    return Actor(user_id=user, email="annie.review@beacon.li", name="Annie Head", role="sales_head")


async def _status(session, enrollment) -> str:
    return (await session.get(EnrollmentRecord, enrollment.id, populate_existing=True)).status


async def test_a_reps_pause_holds_at_once_and_waits_for_review(db_session):
    rep, _, _, enrollment = await scene(db_session)
    result = await pause_review.pause(db_session, rep, PauseReviewBody(scope="person", enrollment_ids=[enrollment.id], **body().model_dump()), now())
    assert (result.review_status, result.paused) == ("pending", 1)
    assert await _status(db_session, enrollment) == "paused"  # Nothing goes while it waits.
    [item] = [one for one in await pause_review.to_review(db_session, await _annie(db_session)) if one.batch_id == result.batch_id]
    assert (item.scope, item.rep_name, item.comment, [p.name for p in item.people]) == ("person", "Ada Rep", WHY, ["Dana Lee"])
    # Reps can't review.
    with pytest.raises(Forbidden):
        await pause_review.to_review(db_session, rep)


async def test_approve_keeps_it_paused(db_session):
    rep, _, _, enrollment = await scene(db_session)
    view = await pauses.pause_one(db_session, rep, enrollment.id, body(), now())
    assert view.review_status == "pending"
    row = await db_session.get(CampaignPauseRecord, view.id)
    annie = await _annie(db_session)
    await pause_review.approve(db_session, annie, row.batch_id, "Fair", now())
    row = await db_session.get(CampaignPauseRecord, view.id, populate_existing=True)
    assert (row.review_status, row.reviewed_by, row.review_note) == ("approved", annie.user_id, "Fair")
    assert await _status(db_session, enrollment) == "paused"
    with pytest.raises(NotFound):
        await pause_review.send_back(db_session, annie, row.batch_id, None, now())


async def test_send_back_carries_on_and_rings_the_rep(db_session):
    rep, _, contact, enrollment = await scene(db_session)
    view = await pauses.pause_one(db_session, rep, enrollment.id, body(), now())
    row = await db_session.get(CampaignPauseRecord, view.id)
    await pause_review.send_back(db_session, await _annie(db_session), row.batch_id, "Call them first", now())
    row = await db_session.get(CampaignPauseRecord, view.id, populate_existing=True)
    assert row.review_status == "sent_back" and row.resumed_at is not None
    assert await _status(db_session, enrollment) == "active"
    bell = (await db_session.execute(text("SELECT title, body FROM notifications WHERE user_id = :u AND type = 'pause_sent_back'"), {"u": rep.user_id})).one()
    assert bell.title == "Annie pushed something back to you" and "Call them first" in bell.body and "Dana" in bell.body


async def test_a_whole_account_pause_is_one_item_for_every_campaign_there(db_session):
    rep, company, _, first = await scene(db_session)
    other = await person(db_session, rep, company, "Mo")
    second = await enrolled(db_session, rep, await sequence_with(db_session, rep, [email_step(), email_step(2)], name="Second"), other)
    result = await pause_review.pause(db_session, rep, PauseReviewBody(scope="account", company_ids=[company], **body().model_dump()), now())
    assert (result.paused, result.accounts, result.skipped) == (2, 1, [])
    [item] = [one for one in await pause_review.to_review(db_session, await _annie(db_session)) if one.batch_id == result.batch_id]
    assert item.scope == "account" and sorted(p.name for p in item.people) == ["Dana Lee", "Mo Lee"] and len(item.accounts) == 1
    assert {await _status(db_session, first), await _status(db_session, second)} == {"paused"}


async def test_an_admins_own_pause_is_approved_by_themselves(db_session):
    _, _, _, enrollment = await scene(db_session)
    annie = await _annie(db_session)
    view = await pauses.pause_one(db_session, annie, enrollment.id, body(), now())
    row = await db_session.get(CampaignPauseRecord, view.id)
    assert (row.review_status, row.reviewed_by) == ("approved", annie.user_id)
    assert all(one.batch_id != row.batch_id for one in await pause_review.to_review(db_session, annie))


async def test_resuming_before_review_withdraws_it(db_session):
    rep, _, _, enrollment = await scene(db_session)
    view = await pauses.pause_one(db_session, rep, enrollment.id, body(), now())
    await pauses.resume(db_session, rep, view.id, ResumeBody(comment="They wrote back after all."), now())
    assert (await db_session.get(CampaignPauseRecord, view.id, populate_existing=True)).review_status == "withdrawn"


async def test_nothing_running_holds_the_account_for_the_rep_and_pauses_nothing(db_session):
    """Rakesh, 6 Nov 2026 (Jacob's request): Pause account with nothing running used to be refused. It holds the account for that rep instead."""
    rep, company, _, enrollment = await scene(db_session)
    await pauses.pause_one(db_session, rep, enrollment.id, body(), now())
    result = await pause_review.pause(db_session, rep, PauseReviewBody(scope="account", company_ids=[company], **body().model_dump()), now())
    assert (result.paused, result.held, result.skipped) == (0, 1, [])
    # No campaign was paused again: the one earlier pause is all there is, and the hold is the account's.
    rows = (await db_session.scalars(select(CampaignPauseRecord).where(CampaignPauseRecord.enrollment_id == enrollment.id))).all()
    assert len(rows) == 1
    [hold] = (await db_session.scalars(select(AccountHoldRecord))).all()
    assert (hold.company_id, hold.rep_user_id, hold.review_status) == (company, rep.user_id, "pending")
    # Holding it again is still refused, in plain words, and writes nothing more.
    with pytest.raises(Unprocessable, match="already on hold"):
        await pause_review.pause(db_session, rep, PauseReviewBody(scope="account", company_ids=[company], **body().model_dump()), now())
    assert len((await db_session.scalars(select(AccountHoldRecord))).all()) == 1


async def test_approving_a_whole_account_can_mark_it_not_a_fit(db_session):
    from gtm.modules.accounts.models import AccountRecord
    from gtm.modules.prospects.models import ProspectRecord

    rep, company, contact, _ = await scene(db_session)
    result = await pause_review.pause(db_session, rep, PauseReviewBody(scope="account", company_ids=[company], **body().model_dump()), now())
    annie = await _annie(db_session)
    done = await pause_review.approve(db_session, annie, result.batch_id, None, now(), mark_not_a_fit=True)
    assert (done.marked, done.left) == (1, []) and done.people_rejected >= 1
    account = await db_session.get(AccountRecord, company, populate_existing=True)
    assert account.account_status == "not_a_fit" and account.account_status_reason == WHY
    person_row = await db_session.get(ProspectRecord, contact, populate_existing=True)
    assert person_row.prospect_status == "rejected"


async def test_approving_without_the_tick_or_for_one_person_marks_nothing(db_session):
    from gtm.modules.accounts.models import AccountRecord

    rep, company, _, enrollment = await scene(db_session)
    result = await pause_review.pause(db_session, rep, PauseReviewBody(scope="account", company_ids=[company], **body().model_dump()), now())
    annie = await _annie(db_session)
    assert (await pause_review.approve(db_session, annie, result.batch_id, None, now())).marked == 0
    assert (await db_session.get(AccountRecord, company, populate_existing=True)).account_status != "not_a_fit"
    rep2, company2, _, enrollment2 = await scene(db_session)
    view = await pauses.pause_one(db_session, rep2, enrollment2.id, body(), now())
    row = await db_session.get(CampaignPauseRecord, view.id)
    assert (await pause_review.approve(db_session, annie, row.batch_id, None, now(), mark_not_a_fit=True)).marked == 0  # one person's pause is not a verdict on the account
