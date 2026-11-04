"""A rep marks a whole account Not a fit (P0, 4 Nov): people rejected, steps held, no campaign ended; it waits for Annie,
who reassigns it (Not a fit undone, new owners told) or drops it. "Stop for this account" is the rep's own way to end its campaigns."""
from __future__ import annotations

from sqlalchemy import select, text

from gtm.modules.accounts import not_a_fit, rep_not_a_fit
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.accounts.rep_not_a_fit import ReassignIn, RepNotAFitIn
from gtm.modules.outreach import account_campaigns
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, Unprocessable
from tests.gtm.factories import bearer, make_deal, make_user, token_for
from tests.gtm.test_gtm_outreach import company_for, email_step, enrolled, now, person, rep_actor, sequence_with

WHY = "They build everything in-house, no services team."


async def annie(session) -> Actor:
    user = await make_user(session, role="ops", name="Annie Reviewer")
    return Actor(user_id=user, email="annie@beacon.li", name="Annie Reviewer", role="ops", capabilities=frozenset({"review_sales_sourcing"}))


async def _scene(session):
    rep = await rep_actor(session)
    company = await company_for(session, rep)
    sequence = await sequence_with(session, rep, [email_step(), email_step(2)])
    people = [await person(session, rep, company, name) for name in ("Ann", "Bea")]
    enrollments = [await enrolled(session, rep, sequence, contact) for contact in people]
    return rep, company, people, [enrollment.id for enrollment in enrollments]


async def _status(session, enrollment_id) -> str:
    return (await session.get(EnrollmentRecord, enrollment_id, populate_existing=True)).status


async def _bells(session, user_id) -> list[str]:
    return [row[0] for row in await session.execute(text("SELECT title FROM notifications WHERE user_id = :u AND type = 'account_nudge'"), {"u": user_id})]


async def test_a_rep_marks_their_account_and_no_campaign_ends(db_session):
    rep, company, people, enrollments = await _scene(db_session)
    stranger = await rep_actor(db_session)
    try:
        await rep_not_a_fit.mark(db_session, stranger, company, RepNotAFitIn(reason=WHY), now())
        raise AssertionError("someone else's account")
    except Forbidden:
        await db_session.rollback()
    marked = await rep_not_a_fit.mark(db_session, rep, company, RepNotAFitIn(reason=WHY), now())
    assert marked.prospects_rejected == 2
    account = await db_session.get(AccountRecord, company, populate_existing=True)
    assert account.account_status == not_a_fit.STATUS
    assert {(await db_session.get(ProspectRecord, p, populate_existing=True)).prospect_status for p in people} == {"rejected"}
    assert [await _status(db_session, e) for e in enrollments] == ["active", "active"]


async def test_a_live_deal_keeps_it_off(db_session):
    rep, company, _, _ = await _scene(db_session)
    await make_deal(db_session, company, stage="demo_done")
    await db_session.commit()
    try:
        await rep_not_a_fit.mark(db_session, rep, company, RepNotAFitIn(reason=WHY), now())
        raise AssertionError("live deal")
    except Unprocessable:
        pass


async def test_annie_reassigns_it_back_into_play_with_new_owners_who_are_told(db_session):
    rep, company, people, enrollments = await _scene(db_session)
    await rep_not_a_fit.mark(db_session, rep, company, RepNotAFitIn(reason=WHY), now())
    reviewer = await annie(db_session)
    new_ae = await make_user(db_session, role="ae", name="Nia New")
    left = await make_user(db_session, role="ae", name="Lou Left", is_active=False)
    await db_session.commit()
    try:
        await rep_not_a_fit.listing(db_session, rep)
        raise AssertionError("reps don't see Annie's queue")
    except Forbidden:
        pass

    items = await rep_not_a_fit.listing(db_session, reviewer)
    assert [(item.company, item.reason, item.prospects_rejected, item.marked_by) for item in items] == [("Acme", WHY, 2, "Ada Rep")]
    assert items[0].suggested_ae is not None and items[0].suggested_ae.id != rep.user_id
    try:
        await rep_not_a_fit.reassign(db_session, reviewer, items[0].id, ReassignIn(ae_id=left), now())
        raise AssertionError("someone who has left")
    except Unprocessable:
        await db_session.rollback()

    done = await rep_not_a_fit.reassign(db_session, reviewer, items[0].id, ReassignIn(ae_id=new_ae), now())
    assert (done.prospects_back, done.prospects_moved, done.told) == (2, 2, ["Nia New"])
    account = await db_session.get(AccountRecord, company, populate_existing=True)
    assert account.account_status != not_a_fit.STATUS and account.assigned_to_id == new_ae
    for p in people:
        prospect = await db_session.get(ProspectRecord, p, populate_existing=True)
        assert prospect.prospect_status == "ready" and prospect.assigned_to_id == new_ae
    sender = (await db_session.get(EnrollmentRecord, enrollments[0], populate_existing=True)).sender_id
    assert sender == new_ae
    assert await _bells(db_session, new_ae) == ["Annie Reviewer gave you Acme"]
    assert await rep_not_a_fit.listing(db_session, reviewer) == []


async def test_annie_drops_it_and_it_stays_not_a_fit_with_no_owners(db_session):
    rep, company, people, _ = await _scene(db_session)
    await rep_not_a_fit.mark(db_session, rep, company, RepNotAFitIn(reason=WHY), now())
    reviewer = await annie(db_session)
    await db_session.commit()
    item = (await rep_not_a_fit.listing(db_session, reviewer))[0]
    await rep_not_a_fit.drop(db_session, reviewer, item.id, now())
    account = await db_session.get(AccountRecord, company, populate_existing=True)
    assert (account.account_status, account.assigned_to_id) == (not_a_fit.STATUS, None)
    assert {(await db_session.get(ProspectRecord, p, populate_existing=True)).assigned_to_id for p in people} == {None}


async def test_stop_for_this_account_lists_then_ends_only_the_reps_own(db_session):
    rep, company, people, enrollments = await _scene(db_session)
    other = await rep_actor(db_session)
    theirs = await sequence_with(db_session, other, [email_step()], name="Theirs")
    outsider = await person(db_session, other, company, "Cal", assigned_to_id=other.user_id)
    their_enrollment = (await enrolled(db_session, other, theirs, outsider)).id

    # The other rep only sends to Cal here, so Cal's is theirs to stop; the account's AE may stop them all.
    preview = await account_campaigns.stop_preview(db_session, other, company)
    assert preview.company == "Acme" and sorted((line.person, line.yours) for line in preview.lines) == [("Ann Lee", False), ("Bea Lee", False), ("Cal Lee", True)]
    stopped = await account_campaigns.stop_account(db_session, other, company, now())
    assert (stopped.done, stopped.skipped) == (1, 2)
    assert await _status(db_session, their_enrollment) == "stopped"
    assert [await _status(db_session, e) for e in enrollments] == ["active", "active"]

    assert all(line.yours for line in (await account_campaigns.stop_preview(db_session, rep, company)).lines)
    stopped = await account_campaigns.stop_account(db_session, rep, company, now())
    assert (stopped.done, stopped.skipped) == (2, 0)
    assert [await _status(db_session, e) for e in enrollments] == ["stopped", "stopped"]
    assert (await db_session.get(EnrollmentRecord, enrollments[0])).stop_reason == account_campaigns.STOP_REASON


async def test_the_routes(db_session, api):
    rep, company, _, _ = await _scene(db_session)
    reviewer = await annie(db_session)
    await db_session.commit()
    headers = bearer(token_for(rep.user_id, "ae"))
    marked = await api.post(f"/api/v2/accounts/{company}/rep-not-a-fit", json={"reason": WHY}, headers=headers)
    assert marked.status_code == 200 and marked.json()["prospects_rejected"] == 2, marked.text
    assert (await api.get("/api/v2/accounts/rep-not-a-fit", headers=headers)).status_code == 403
    assert (await api.get(f"/api/v2/outreach/accounts/{company}/stop-all", headers=headers)).status_code == 200
    rows = (await db_session.execute(select(rep_not_a_fit.RepNotAFitRecord))).scalars().all()
    assert len(rows) == 1 and reviewer.user_id
