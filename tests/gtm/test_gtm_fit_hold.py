"""Nothing goes to a Not a fit account or a rejected person (Rakesh's "A", 4 Nov): held at the moment of sending, never ended, back to the rep once undone."""
from __future__ import annotations

from datetime import timedelta

import pytest
from gtm.modules.accounts import not_a_fit
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.linkedin_send import queue
from gtm.modules.outreach import actions, delivery, fit_hold, page, send_now
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.outreach.schemas import BulkApprove
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord
from gtm.platform.errors import Unprocessable
from tests.gtm.test_gtm_linkedin_send import WORKING, _approved as linkedin_approved, _campaign_step, _item
from tests.gtm.test_gtm_outreach import rep_actor
from tests.gtm.test_gtm_outreach_sending import FakeGmail, approved, fresh, moment, reachable, scene, tick, workspace_in_utc, written  # noqa: F401

_d = OutreachDraftRecord


@pytest.fixture
def gmail() -> FakeGmail:
    return FakeGmail()


async def _account_of(session, contact) -> AccountRecord:
    person = await session.get(ProspectRecord, contact)
    return await session.get(AccountRecord, person.company_id)


async def _not_a_fit(session, rep, contact, when) -> AccountRecord:
    account = await _account_of(session, contact)
    await not_a_fit.mark(session, account, "Too small for us", rep.user_id, when)
    await session.flush()
    return account


async def _still_running(session, draft: _d) -> None:
    """The campaign isn't ended and the step hasn't moved on."""
    enrollment = await session.get(EnrollmentRecord, draft.enrollment_id, populate_existing=True)
    run = await session.get(RunRecord, draft.run_id, populate_existing=True)
    assert enrollment.status == "active" and run.status in ("waiting", "scheduled")


# Email


async def test_an_approved_email_to_a_not_a_fit_account_is_held_with_the_reason(db_session, gmail):
    rep, contact, _ = await scene(db_session)
    draft = await approved(db_session, rep, contact, moment())
    account = await _not_a_fit(db_session, rep, contact, moment())
    assert (await tick(db_session, gmail, moment()))["sent"] == 0 and gmail.sent == []
    await fresh(db_session, draft)
    assert (draft.status, draft.delivery_state, draft.reason_code) == ("held", delivery.NEEDS_YOU, fit_hold.CODE)
    assert draft.reason_text == f"Not sent: {account.name} is marked Not a fit. Pause the account, or end the campaign."
    await _still_running(db_session, draft)
    # Another minute changes nothing: it stays held, and nothing goes.
    assert (await tick(db_session, gmail, moment() + timedelta(minutes=1)))["sent"] == 0


async def test_an_approved_email_to_a_rejected_person_is_held(db_session, gmail):
    rep, contact, _ = await scene(db_session)
    draft = await approved(db_session, rep, contact, moment())
    (await db_session.get(ProspectRecord, contact)).prospect_status = "rejected"
    await db_session.flush()
    assert (await tick(db_session, gmail, moment()))["sent"] == 0 and gmail.sent == []
    await fresh(db_session, draft)
    assert draft.status == "held" and draft.reason_text == fit_hold.PERSON_NOTE
    await _still_running(db_session, draft)


async def test_undoing_not_a_fit_puts_it_back_to_approve_and_then_it_goes(db_session, gmail):
    rep, contact, _ = await scene(db_session)
    draft = await approved(db_session, rep, contact, moment())
    account = await _not_a_fit(db_session, rep, contact, moment())
    await tick(db_session, gmail, moment())
    await not_a_fit.undo(db_session, account, rep.user_id, moment())
    await db_session.flush()
    await tick(db_session, gmail, moment() + timedelta(minutes=1))
    await fresh(db_session, draft)
    assert (draft.status, draft.delivery_state, draft.hold_reason, draft.approved_at) == ("draft", None, None, None)
    await actions.approve(db_session, rep, draft.id, moment() + timedelta(minutes=2))
    assert (await tick(db_session, gmail, moment() + timedelta(minutes=3)))["sent"] == 1
    await fresh(db_session, draft)
    assert draft.status == "sent"


async def test_someone_on_a_good_account_is_unaffected(db_session, gmail):
    rep, contact, _ = await scene(db_session)
    _, elsewhere, _ = await scene(db_session, first="Sam", rep=rep)
    draft = await approved(db_session, rep, contact, moment())
    await _not_a_fit(db_session, rep, elsewhere, moment())
    assert (await tick(db_session, gmail, moment()))["sent"] == 1
    await fresh(db_session, draft)
    assert draft.status == "sent" and draft.reason_code is None


async def test_approving_one_is_refused_with_why_alone_or_together_and_nothing_sends(db_session, gmail):
    # Rakesh, 4 Nov: a held step offers only Pause. Approving one used to approve and hold it again at once.
    rep, contact, _ = await scene(db_session)
    draft = await written(db_session, contact, "Hello Dana", "Quick question")
    account = await _not_a_fit(db_session, rep, contact, moment())
    with pytest.raises(Unprocessable, match=account.name):
        await actions.approve(db_session, rep, draft.id, moment())
    draft.opened_at = moment()
    await db_session.flush()
    result = await actions.bulk_approve(db_session, rep, BulkApprove(ids=[draft.id]), moment())
    assert result.approved == 0 and account.name in result.skipped[0].reason
    await fresh(db_session, draft)
    assert draft.status == "draft" and draft.approved_at is None
    assert (await tick(db_session, gmail, moment()))["sent"] == 0


async def test_send_now_says_why_and_sends_nothing(db_session, gmail):
    rep, contact, _ = await scene(db_session)
    draft = await approved(db_session, rep, contact, moment())
    await _not_a_fit(db_session, rep, contact, moment())
    with pytest.raises(Unprocessable, match="Not a fit"):
        await send_now.send(db_session, rep, draft.id, approve=False, after_hours_ok=True, now=moment())
    assert (await tick(db_session, gmail, moment()))["sent"] == 0
    await fresh(db_session, draft)
    assert draft.status == "held"


async def test_review_and_send_shows_them_in_needs_you_before_and_after_approval(db_session, gmail):
    rep, contact, _ = await scene(db_session)
    draft = await written(db_session, contact, "Hello Dana", "Quick question")
    await _not_a_fit(db_session, rep, contact, moment())
    account = await _account_of(db_session, contact)
    shown = await page.build(db_session, rep, None, "UTC", moment())
    # One card for the account (10 Nov 2026), not one for each person and step.
    assert shown.needs_you == [] and [(one.company_id, one.people) for one in shown.fit_accounts] == [(account.id, 1)]
    assert draft.id not in {card.id for card in [*shown.needs_you, *shown.due_today, *shown.overdue, *shown.upcoming]}
    with pytest.raises(Unprocessable):
        await actions.approve(db_session, rep, draft.id, moment())
    after = await page.build(db_session, rep, None, "UTC", moment())
    assert after.needs_you == [] and [one.company_id for one in after.fit_accounts] == [account.id] and "Not a fit" in after.fit_accounts[0].why


async def test_skip_closes_the_held_step(db_session, gmail):
    from gtm.modules.outreach import step_actions

    rep, contact, _ = await scene(db_session)
    draft = await approved(db_session, rep, contact, moment())
    await _not_a_fit(db_session, rep, contact, moment())
    await tick(db_session, gmail, moment())
    await step_actions.skip(db_session, rep, draft.id, moment())
    await fresh(db_session, draft)
    assert draft.status == "skipped" and gmail.sent == []


async def test_skip_on_a_held_step_leaves_the_campaign_running_and_the_next_step_is_held_too(db_session, gmail):
    """Rakesh, 4 Nov: "Don't end a campaign automatically yourself, let the rep end the campaign themselves." """
    from gtm.modules.outreach import step_actions
    from tests.gtm.test_gtm_outreach_sending import new_step

    rep, contact, enrollment = await scene(db_session, [new_step(), new_step(1)])
    draft = await approved(db_session, rep, contact, moment())
    account = await _not_a_fit(db_session, rep, contact, moment())
    await tick(db_session, gmail, moment())
    await step_actions.skip(db_session, rep, draft.id, moment())
    await db_session.refresh(enrollment)
    assert enrollment.status == "active" and enrollment.stop_reason is None
    following = await written(db_session, contact, "Hello again Dana", "One more thing")
    assert following.id != draft.id and following.step_index == draft.step_index + 1
    with pytest.raises(Unprocessable, match=account.name):
        await actions.approve(db_session, rep, following.id, moment(days=1))
    assert (await tick(db_session, gmail, moment(days=1)))["sent"] == 0 and gmail.sent == []
    shown = await page.build(db_session, rep, None, "UTC", moment(days=1))
    assert shown.needs_you == [] and [one.company_id for one in shown.fit_accounts] == [account.id]


# LinkedIn


async def test_a_linkedin_step_isnt_served_to_watchtower_and_is_held(db_session):
    rep = await rep_actor(db_session)
    draft = await linkedin_approved(db_session, rep)
    account = await _not_a_fit(db_session, rep, draft.contact_id, WORKING)
    assert await queue.next_items(db_session, rep.user_id, 10, WORKING) == []
    assert (await _item(db_session, draft.id)).status == "cancelled"
    await fresh(db_session, draft)
    assert draft.status == "held" and draft.reason_text == fit_hold.ACCOUNT_NOTE.format(account=account.name)
    await _still_running(db_session, draft)


async def test_a_linkedin_step_to_a_rejected_person_isnt_served(db_session):
    rep = await rep_actor(db_session)
    draft = await linkedin_approved(db_session, rep)
    (await db_session.get(ProspectRecord, draft.contact_id)).prospect_status = "rejected"
    await db_session.flush()
    assert await queue.next_items(db_session, rep.user_id, 10, WORKING) == []
    await fresh(db_session, draft)
    assert draft.reason_text == fit_hold.PERSON_NOTE


async def test_approving_a_linkedin_step_after_not_a_fit_puts_nothing_on_the_queue(db_session):
    rep = await rep_actor(db_session)
    draft = await _campaign_step(db_session, rep)
    await _not_a_fit(db_session, rep, draft.contact_id, WORKING)
    with pytest.raises(Unprocessable):
        await actions.approve(db_session, rep, draft.id, WORKING)
    with pytest.raises(Unprocessable):
        await actions.mark_sent(db_session, rep, draft.id, WORKING)  # Nor marked sent: nothing goes to them.
    assert await _item(db_session, draft.id) is None


async def test_restoring_the_linkedin_step_lets_it_go_again(db_session, gmail):
    rep = await rep_actor(db_session)
    draft = await linkedin_approved(db_session, rep)
    account = await _not_a_fit(db_session, rep, draft.contact_id, WORKING)
    await queue.next_items(db_session, rep.user_id, 10, WORKING)
    await not_a_fit.undo(db_session, account, rep.user_id, WORKING)
    assert await fit_hold.release(db_session, WORKING) == 1
    await db_session.flush()
    await fresh(db_session, draft)
    assert draft.status == "draft"
    await actions.approve(db_session, rep, draft.id, WORKING)
    assert [item["contact_id"] for item in await queue.next_items(db_session, rep.user_id, 10, WORKING)] == [draft.contact_id]


async def test_someone_who_chose_to_start_past_the_set_aside_account_still_sends(db_session):
    from gtm.modules.sequences import rules
    from gtm.platform.access_log import AccessEventRecord

    rep = await rep_actor(db_session)
    draft = await linkedin_approved(db_session, rep)
    await _not_a_fit(db_session, rep, draft.contact_id, WORKING)
    db_session.add(AccessEventRecord(actor_id=rep.user_id, action=rules.OVERRIDE, target_type="enrollment", target_id=str(draft.enrollment_id), summary="Started past the blocker", detail={"blockers": [rules.SET_ASIDE]}))
    await db_session.flush()
    assert len(await queue.next_items(db_session, rep.user_id, 10, WORKING)) == 1


async def test_held_steps_show_on_my_day_with_the_reason(db_session, gmail):
    from gtm.modules.outreach import deliveries

    rep, contact, _ = await scene(db_session)
    draft = await approved(db_session, rep, contact, moment())
    account = await _not_a_fit(db_session, rep, contact, moment())
    await tick(db_session, gmail, moment())
    board = await deliveries.build(db_session, rep, None, "UTC", None, delivery.NEEDS_YOU, moment())
    # The account has one card (10 Nov 2026), and the step has none of its own.
    assert [item for item in board.items if item.id == draft.id] == [] and board.counts.needs_you == 0
    assert len(board.fit_accounts) == 1 and board.fit_accounts[0].company_id == account.id and account.name in board.fit_accounts[0].why


async def test_a_hold_the_rep_placed_takes_the_account_card_away(db_session, gmail):
    import uuid

    from gtm.modules.outreach import deliveries, holds
    from gtm.modules.outreach.schemas import PauseBody

    rep, contact, _ = await scene(db_session)
    await approved(db_session, rep, contact, moment())
    account = await _not_a_fit(db_session, rep, contact, moment())
    await tick(db_session, gmail, moment())
    assert len((await deliveries.build(db_session, rep, None, "UTC", None, None, moment())).fit_accounts) == 1
    await holds.place(db_session, rep, account.id, PauseBody(reason="other", comment="Not a fit, so holding it for now."), moment(), review="approved", batch_id=uuid.uuid4())
    await db_session.flush()
    assert (await deliveries.build(db_session, rep, None, "UTC", None, None, moment())).fit_accounts == []


def test_only_a_hold_about_the_account_gets_the_account_card():
    assert fit_hold.is_account_level(fit_hold.ACCOUNT_NOTE.format(account="Acme")) and fit_hold.is_account_level(fit_hold.PARTNER_NOTE.format(account="Acme", status="Not a fit"))
    assert not fit_hold.is_account_level(fit_hold.PERSON_NOTE) and not fit_hold.is_account_level(fit_hold.FINANCE_NOTE) and not fit_hold.is_account_level(None)


# Waiting for room


async def test_a_waiting_campaign_at_a_not_a_fit_account_doesnt_start_and_its_place_goes_to_the_next(db_session):
    from sqlalchemy import select, text

    from gtm.modules.outreach import campaign, capacity
    from gtm.modules.sequences import engine, enroll
    from gtm.modules.sequences.manage import _store
    from gtm.modules.sequences.schemas import EnrollIn
    from tests.gtm.test_gtm_outreach import company_for, email_step, now, person, sequence_with

    rep = await rep_actor(db_session, inboxes=1)
    await _store(db_session, rep, {"outreach": {"inboxes_per_rep": 1, "inbox_cap": 2}})
    sequence = await sequence_with(db_session, rep, [email_step()])
    good = await company_for(db_session, rep, name="Good Co")
    bad = await company_for(db_session, rep, name="Parked Co")
    one = await person(db_session, rep, good, "One")
    two = await person(db_session, rep, good, "Two")
    three = await person(db_session, rep, bad, "Three")
    four = await person(db_session, rep, await company_for(db_session, rep, name="Fine Co"), "Four")
    assert (await enroll.enroll(db_session, rep, sequence, EnrollIn(prospect_ids=[one, two, three, four]))).queued == 2
    waiting = {row.contact_id: row for row in (await db_session.scalars(select(EnrollmentRecord).where(EnrollmentRecord.status == "queued"))).all()}
    waiting[three].enrolled_at = waiting[four].enrolled_at - timedelta(minutes=1)  # Three is first in line.
    account = await db_session.get(AccountRecord, bad)
    await not_a_fit.mark(db_session, account, "Too small for us", rep.user_id, now())
    await db_session.flush()

    # Tomorrow there's room for one: it goes to Four, and Three keeps waiting. Nothing ends it.
    tomorrow = now() + timedelta(days=1)
    await db_session.execute(text("UPDATE sequence_step_runs SET due_at = :due WHERE enrollment_id IN (SELECT id FROM enrollments WHERE contact_id = :two)"), {"due": tomorrow + timedelta(days=5), "two": two})
    await db_session.execute(text("UPDATE sequence_step_runs SET due_at = :due WHERE enrollment_id IN (SELECT id FROM enrollments WHERE contact_id = :one)"), {"due": tomorrow, "one": one})
    assert await capacity.room_today(db_session, rep.user_id, await engine.settings(db_session), tomorrow) == 1
    assert await campaign.release_queued(db_session, tomorrow) == 1
    for row in waiting.values():
        await db_session.refresh(row)
    assert (waiting[three].status, waiting[three].stop_reason, waiting[four].status) == ("queued", None, "active")

    shown = await page.build(db_session, rep, None, "UTC", tomorrow)
    assert shown.waiting_for_room == 0 and [(held.contact_id, held.account, held.note) for held in shown.waiting_held] == [(three, "Parked Co", "Parked Co is marked Not a fit.")]

    # Undone, it starts as usual.
    await not_a_fit.undo(db_session, account, rep.user_id, tomorrow)
    later = tomorrow + timedelta(days=7)
    await db_session.execute(text("UPDATE sequence_step_runs SET due_at = :due WHERE status IN ('scheduled', 'waiting', 'queued')"), {"due": later + timedelta(days=30)})
    await db_session.flush()
    assert await capacity.room_today(db_session, rep.user_id, await engine.settings(db_session), later) >= 1
    assert await campaign.release_queued(db_session, later) == 1
    await db_session.refresh(waiting[three])
    assert waiting[three].status == "active"


def test_a_note_held_before_the_no_skip_rule_reads_in_todays_words():
    old = "Not sent: Acme is marked Not a fit. Skip the step or end the campaign."
    assert fit_hold.current(old) == "Not sent: Acme is marked Not a fit. Pause the account, or end the campaign."
    assert fit_hold.reason(old) == fit_hold.reason(fit_hold.current(old)) == "Acme is marked Not a fit."
    assert fit_hold.current("Gmail said no.") == "Gmail said no." and fit_hold.current(None) is None


async def test_a_held_step_leaves_my_day_once_its_campaign_is_paused_and_comes_back_on_resume(db_session, gmail):
    """5 Nov 2026: Dyuthith paused the campaign, and the held step stayed on My day and in Up next."""
    from gtm.modules.outreach import deliveries, pauses
    from gtm.modules.outreach.schemas import PauseBody, ResumeBody

    rep, contact, enrollment = await scene(db_session)
    draft = await approved(db_session, rep, contact, moment())
    await _not_a_fit(db_session, rep, contact, moment())
    await tick(db_session, gmail, moment())

    async def listed() -> tuple[bool, int, int]:
        board = await deliveries.build(db_session, rep, None, "UTC", None, None, moment())
        return draft.id in {item.id for item in board.items}, board.counts.needs_you, len(board.fit_accounts)

    # The account's one card stands in for the step (10 Nov 2026), until the campaign is paused.
    assert await listed() == (False, 0, 1)
    pause = await pauses.pause_one(db_session, rep, enrollment.id, PauseBody(reason="other", comment="Company: not a fit for us, so paused."), moment())
    assert await listed() == (False, 0, 0)
    await pauses.resume(db_session, rep, pause.id, ResumeBody(comment="Back on, they're a fit again."), moment())
    # Resumed with the account still Not a fit: it's the rep's again.
    assert await listed() == (False, 0, 1)


@pytest.mark.parametrize("hold", ["finance title", "deleted account", "rejected person"])
async def test_every_kind_of_hold_leaves_my_day_when_the_account_is_paused_and_a_failed_send_stays(db_session, gmail, hold):
    from gtm.modules.outreach import deliveries, pauses
    from gtm.modules.outreach.schemas import PauseBody

    rep, contact, enrollment = await scene(db_session)
    draft = await approved(db_session, rep, contact, moment())
    person = await db_session.get(ProspectRecord, contact)
    if hold == "finance title":
        person.title = "CFO"
    elif hold == "rejected person":
        person.prospect_status = "rejected"
    await db_session.flush()
    if hold == "deleted account":
        # A gone account's work is hidden outright (accounts.gone); its hold is still set at send time.
        (await _account_of(db_session, contact)).deleted_at = moment()
        await db_session.flush()
    await tick(db_session, gmail, moment())
    board = await deliveries.build(db_session, rep, None, "UTC", None, None, moment())
    listed = draft.id in {item.id for item in board.items}
    # A deleted account's step never shows at all; the others show until the campaign is paused.
    assert listed is (hold != "deleted account")
    company = (await db_session.get(ProspectRecord, contact)).company_id
    await pauses.pause_account(db_session, rep, company, PauseBody(reason="other", comment="Company: nothing to do here, paused."), moment())
    board = await deliveries.build(db_session, rep, None, "UTC", None, None, moment())
    assert draft.id not in {item.id for item in board.items} and board.counts.needs_you == 0


async def test_a_failed_send_keeps_showing_after_the_campaign_is_paused(db_session, gmail):
    from gtm.modules.outreach import deliveries, pauses
    from gtm.modules.outreach.schemas import PauseBody

    rep, contact, enrollment = await scene(db_session)
    draft = await approved(db_session, rep, contact, moment())
    delivery.mark(draft, delivery.NEEDS_YOU, "gmail_failed", "Gmail didn't accept it.", moment())
    draft.status = "failed"
    await db_session.flush()
    await pauses.pause_one(db_session, rep, enrollment.id, PauseBody(reason="other", comment="Company: something else, paused."), moment())
    board = await deliveries.build(db_session, rep, None, "UTC", None, None, moment())
    assert draft.id in {item.id for item in board.items}
