"""Nobody with a finance title, or on a deleted or merged account, is put in a campaign or sent anything (Rakesh, 5 Nov 2026), and no override lets them past."""
from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select

from gtm.modules.linkedin_send import queue
from gtm.modules.outreach import actions, fit_hold
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.prospects.persona import is_finance_title
from gtm.modules.sequences import enroll as enroll_module, manage, rules, service
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.platform.access_log import AccessEventRecord
from gtm.platform.errors import Unprocessable
from tests.gtm.factories import bearer, make_account, make_prospect, make_user, token_for
from tests.gtm.test_gtm_fit_hold import _still_running
from tests.gtm.test_gtm_linkedin_send import WORKING, _approved as linkedin_approved, _campaign_step
from tests.gtm.test_gtm_outreach import rep_actor
from tests.gtm.test_gtm_outreach_sending import FakeGmail, approved, fresh, moment, reachable, scene, tick, workspace_in_utc  # noqa: F401
from tests.gtm.test_gtm_sequence_override import add, admin_headers, check_one, live


@pytest.mark.parametrize("title", ["CFO", "Chief Financial Officer", "VP Finance", "VP of Finance", "Head of Finance", "Director of Finance", "Group CFO"])
def test_finance_titles(title):
    assert is_finance_title(title)


@pytest.mark.parametrize("title", ["Chief Operating & Financial Officer", "CFO & COO", "VP Finance and Operations", "Finance Manager", "CTO", "VP Professional Services", None])
def test_mixed_and_other_titles_arent_finance_for_now(title):
    assert not is_finance_title(title)


@pytest.fixture
def gmail() -> FakeGmail:
    return FakeGmail()


async def _retitle(session, contact, title) -> None:
    (await session.get(ProspectRecord, contact)).title = title
    await session.flush()


# Enrolling


@pytest.fixture
def sequences_open(monkeypatch):
    """As test_gtm_sequence_override's, but only for the tests that ask: the sending tests' campaigns are reviewed."""
    async def open_to_everyone(session, sequence):
        return False

    monkeypatch.setattr(service, "NEW_ARE_REVIEWED", False)
    monkeypatch.setattr(manage, "NEW_ARE_REVIEWED", False)
    monkeypatch.setattr(enroll_module, "closed_to_new_people", open_to_everyone)


async def test_nobody_can_add_a_cfo_not_even_an_admin_overriding(api, db_session, sequences_open):
    ae_id = await make_user(db_session, role="ae")
    ae, admin = bearer(token_for(ae_id, "ae")), await admin_headers(db_session)
    sequence = await live(api, admin)
    person = await make_prospect(db_session, await make_account(db_session, name="Acme", assigned_to_id=ae_id), assigned_to_id=ae_id, title="Chief Financial Officer")
    for headers in (ae, admin):
        held = await check_one(api, sequence, person, headers)
        assert (held["ok"], held["reason"], held["blockers"], held["can_override"]) == (False, rules.FINANCE, [], False)
        result = await add(api, sequence, person, headers)
        assert result["enrolled"] == 0 and result["skipped"][0]["reason"] == rules.FINANCE
    assert await db_session.scalar(select(EnrollmentRecord.id).where(EnrollmentRecord.contact_id == person)) is None


async def test_adding_everyone_or_automatically_skips_them_and_takes_the_rest(api, db_session):
    ae_id = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Acme", assigned_to_id=ae_id)
    cfo = await make_prospect(db_session, account, assigned_to_id=ae_id, title="CFO")
    vp = await make_prospect(db_session, account, assigned_to_id=ae_id, title="VP Professional Services")
    mixed = await make_prospect(db_session, account, assigned_to_id=ae_id, title="Chief Operating & Financial Officer")
    for how in ({"everyone": True}, {"automatic": True}):
        found = {c.prospect_id: c for c in await rules.checks(db_session, actor_id=ae_id, is_admin=False, role="ae", prospect_ids=[cfo, vp, mixed], emails=False, settings={}, reviewed=True, overriding=[cfo], **how)}
        assert (found[cfo].ok, found[cfo].reason, found[cfo].can_override) == (False, rules.FINANCE, False)
        assert found[vp].ok and found[mixed].ok, how


# Sending


async def test_an_approved_email_to_a_cfo_is_held_not_sent_and_goes_back_once_the_title_changes(db_session, gmail):
    rep, contact, _ = await scene(db_session)
    draft = await approved(db_session, rep, contact, moment())
    await _retitle(db_session, contact, "CFO")
    assert (await tick(db_session, gmail, moment()))["sent"] == 0 and gmail.sent == []
    await fresh(db_session, draft)
    assert (draft.status, draft.reason_code, draft.reason_text) == ("held", fit_hold.CODE, fit_hold.FINANCE_NOTE)
    assert fit_hold.reason(fit_hold.FINANCE_NOTE) == rules.FINANCE
    await _still_running(db_session, draft)
    with pytest.raises(Unprocessable, match="Finance titles|finance titles"):
        await actions.approve(db_session, rep, draft.id, moment())
    # Their title changes to one we target: back to the rep to approve.
    await _retitle(db_session, contact, "VP Professional Services")
    await tick(db_session, gmail, moment() + timedelta(minutes=1))
    await fresh(db_session, draft)
    assert (draft.status, draft.approved_at) == ("draft", None)


async def test_a_linkedin_step_to_a_cfo_isnt_served_to_watchtower_or_marked_sent(db_session):
    rep = await rep_actor(db_session)
    draft = await linkedin_approved(db_session, rep)
    await _retitle(db_session, draft.contact_id, "VP of Finance")
    assert await queue.next_items(db_session, rep.user_id, 10, WORKING) == []
    await fresh(db_session, draft)
    assert draft.status == "held" and draft.reason_text == fit_hold.FINANCE_NOTE
    step = await _campaign_step(db_session, rep)
    await _retitle(db_session, step.contact_id, "CFO")
    with pytest.raises(Unprocessable):
        await actions.mark_sent(db_session, rep, step.id, WORKING)


async def test_an_override_past_a_set_aside_account_doesnt_let_a_cfo_through(db_session):
    rep = await rep_actor(db_session)
    draft = await linkedin_approved(db_session, rep)
    db_session.add(AccessEventRecord(actor_id=rep.user_id, action=rules.OVERRIDE, target_type="enrollment", target_id=str(draft.enrollment_id), summary="Started past the blocker", detail={"blockers": [rules.SET_ASIDE]}))
    await _retitle(db_session, draft.contact_id, "CFO")
    assert await queue.next_items(db_session, rep.user_id, 10, WORKING) == []
    assert await fit_hold.note_of(db_session, draft.enrollment_id) == fit_hold.FINANCE_NOTE


# Deleted or merged accounts


async def _account_gone(session, contact, how: str) -> None:
    from gtm.modules.accounts.models import AccountRecord

    person = await session.get(ProspectRecord, contact)
    account = await session.get(AccountRecord, person.company_id)
    if how == "deleted":
        account.deleted_at = moment()
    else:
        account.merged_into_id = await make_account(session, name="Survivor")
    await session.flush()


@pytest.mark.parametrize("how", ["deleted", "merged"])
async def test_nobody_on_a_deleted_or_merged_account_can_be_added(db_session, how):
    ae_id = await make_user(db_session, role="ae")
    person = await make_prospect(db_session, await make_account(db_session, name="Acme", assigned_to_id=ae_id), assigned_to_id=ae_id, title="VP Professional Services")
    await _account_gone(db_session, person, how)
    [check] = await rules.checks(db_session, actor_id=ae_id, is_admin=True, role="ae", prospect_ids=[person], emails=False, settings={}, reviewed=True, overriding=[person])
    assert (check.ok, check.reason, check.can_override) == (False, "Their account was deleted.", False)


@pytest.mark.parametrize("how", ["deleted", "merged"])
async def test_a_step_on_a_deleted_account_is_held_and_shown_nowhere(db_session, gmail, how):
    from gtm.modules.outreach import deliveries, page

    rep, contact, _ = await scene(db_session)
    draft = await approved(db_session, rep, contact, moment())
    await _account_gone(db_session, contact, how)
    assert (await tick(db_session, gmail, moment()))["sent"] == 0 and gmail.sent == []
    await fresh(db_session, draft)
    assert (draft.status, draft.reason_text) == ("held", fit_hold.GONE_NOTE)
    shown = await page.build(db_session, rep, None, "UTC", moment())
    assert str(draft.id) not in shown.model_dump_json()
    assert draft.id not in {item.id for item in await deliveries._steps(db_session, rep.user_id, moment() - timedelta(days=1), moment() + timedelta(days=1), None)}


async def test_a_linkedin_step_on_a_deleted_account_isnt_served_to_watchtower(db_session):
    rep = await rep_actor(db_session)
    draft = await linkedin_approved(db_session, rep)
    await _account_gone(db_session, draft.contact_id, "deleted")
    assert await queue.next_items(db_session, rep.user_id, 10, WORKING) == []
    await fresh(db_session, draft)
    assert draft.status == "held" and draft.reason_text == fit_hold.GONE_NOTE


async def test_a_held_step_says_why_and_has_no_skip_on_the_prospects_page(db_session):
    from gtm.modules.sequences import views

    rep = await rep_actor(db_session)
    draft = await linkedin_approved(db_session, rep)
    enrollment = await db_session.get(EnrollmentRecord, draft.enrollment_id)
    assert not any(run.held for run in (await views.enrollment_view(db_session, enrollment)).runs)
    await _retitle(db_session, draft.contact_id, "CFO")
    shown = (await views.enrollment_view(db_session, enrollment)).runs
    assert any(run.held == fit_hold.FINANCE_NOTE for run in shown)
    assert all(run.held is None for run in shown if run.status in ("done", "sent", "skipped"))


# Saying so before anyone tries (5 Nov 2026)


async def test_the_prospect_says_nobody_can_add_them_and_the_dialog_lists_them_before_a_sequence(api, db_session):
    admin = await admin_headers(db_session)
    account = await make_account(db_session, name="Acme")
    cfo = await make_prospect(db_session, account, first_name="Chris", last_name="Murray", title="CFO")
    vp = await make_prospect(db_session, account, title="VP Professional Services")
    assert (await api.get(f"/api/v2/prospects/{cfo}", headers=admin)).json()["never_enrolled"] == rules.FINANCE
    assert (await api.get(f"/api/v2/prospects/{vp}", headers=admin)).json()["never_enrolled"] is None
    left = (await api.post("/api/v2/sequences/left-out", json={"prospect_ids": [str(cfo), str(vp)]}, headers=admin)).json()
    assert left == [{"prospect_id": str(cfo), "name": "Chris Murray", "reason": rules.FINANCE}]


async def test_a_skipped_step_doesnt_still_say_going_now(db_session, gmail):
    from gtm.modules.outreach import delivery, deliveries

    rep, contact, _ = await scene(db_session)
    draft = await approved(db_session, rep, contact, moment())
    delivery.mark(draft, delivery.QUEUED, "send_now", "Going now: Bhavya pressed Send now.", moment())
    draft.status = "skipped"
    await db_session.flush()
    [step] = [s for s in (await deliveries.for_contact(db_session, contact)).steps if s.id == draft.id]
    assert (step.state, step.reason) == (delivery.SKIPPED, None)
    # Ended with the campaign: cancelled, and nothing went.
    draft.status = "discarded"
    await db_session.flush()
    [step] = [s for s in (await deliveries.for_contact(db_session, contact)).steps if s.id == draft.id]
    assert (step.state, step.reason) == (delivery.SKIPPED, deliveries.CANCELLED)


async def test_going_now_only_while_a_send_now_stands(db_session, gmail):
    from gtm.modules.outreach import delivery, deliveries

    rep, contact, _ = await scene(db_session)
    draft = await approved(db_session, rep, contact, moment())
    # The words are there, but nobody's Send now is: an approval waiting on the inbox's limit.
    delivery.mark(draft, delivery.QUEUED, "send_now", "Going now: Bhavya pressed Send now.", moment())
    draft.send_now_at, draft.send_note = None, "Today's limit on this inbox is used up."
    await db_session.flush()
    [step] = [s for s in (await deliveries.for_contact(db_session, contact)).steps if s.id == draft.id]
    assert step.reason == "Today's limit on this inbox is used up."
    draft.send_now_at = moment()
    await db_session.flush()
    [step] = [s for s in (await deliveries.for_contact(db_session, contact)).steps if s.id == draft.id]
    assert step.reason == "Going now: Bhavya pressed Send now."
