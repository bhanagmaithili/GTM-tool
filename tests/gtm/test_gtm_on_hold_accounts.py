"""No outreach to anyone at an account while it has a deal on hold; steps of a running campaign are held, never ended, and come back when the deal leaves On hold (Rakesh, 16 Nov 2026)."""
from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import text

from gtm.modules.linkedin_send import queue
from gtm.modules.outreach import actions, delivery, fit_hold
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import deal_people, engine, rules
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord
from gtm.platform import workspace
from tests.gtm.factories import link_stakeholder, make_account, make_deal, make_prospect, make_user
from tests.gtm.test_gtm_linkedin_send import WORKING, _approved as linkedin_approved, _item
from tests.gtm.test_gtm_outreach import rep_actor
from tests.gtm.test_gtm_outreach_sending import FakeGmail, approved, fresh, moment, reachable, scene, tick, workspace_in_utc, written  # noqa: F401

REASON = "This account has an on-hold deal: outreach paused until it moves out of on hold."
NOTE = "Not sent: this account has an on-hold deal: outreach paused until it moves out of on hold."
# How each way of adding someone asks the checks: by hand, everyone at the account, Start campaign and events (reviewed), lead automation
# (as the SDR), the Monday drafts (automatic), and an admin.
PATHS = {
    "by hand": {},
    "everyone at the account": {"everyone": True},
    "start campaign, events": {"reviewed": True},
    "lead automation": {"reviewed": True, "automatic": False, "as_sender": "rep", "role": "sdr"},
    "monday drafts": {"reviewed": True, "automatic": True},
    "admin": {"reviewed": True, "is_admin": True},
}


@pytest.fixture
def gmail() -> FakeGmail:
    return FakeGmail()


async def _account_with(session, stage: str, *, deal_workspace: str | None = None):
    """The deal's own owner, who is also the account's AE: every waiver the open-deal rules give. One person is on the deal, a colleague isn't."""
    rep = await make_user(session, role="ae", name="Owen Owner")
    account = await make_account(session, name="Parked", assigned_to_id=rep)
    deal = await make_deal(session, account, name="Parked - Beacon", stage=stage, assigned_to_id=rep, **({"workspace": deal_workspace} if deal_workspace else {}))
    on_deal = await make_prospect(session, account, assigned_to_id=rep, title="VP Services")
    await link_stakeholder(session, deal, on_deal)
    colleague = await make_prospect(session, account, assigned_to_id=rep, first_name="Cole", title="VP Delivery")
    return rep, on_deal, colleague, deal


async def _check(session, rep, person, **how):
    conf = await engine.settings(session)
    how = {key: (rep if value == "rep" else value) for key, value in how.items()}
    return (await rules.checks(session, actor_id=rep, prospect_ids=[person], emails=False, settings=conf, **{"is_admin": False, **how}))[0]


@pytest.mark.parametrize("path", list(PATHS))
async def test_nobody_at_an_account_with_an_on_hold_deal_joins_by_any_path_and_nobody_can_override(db_session, path):
    rep, on_deal, colleague, _ = await _account_with(db_session, "on_hold")
    for person in (on_deal, colleague):  # the people on the deal and everyone else at the account
        found = await _check(db_session, rep, person, **PATHS[path])
        assert (found.ok, found.reason, found.can_override, found.blockers) == (False, REASON, False, [])
        assert (await _check(db_session, rep, person, **PATHS[path], overriding=[person])).ok is False


@pytest.mark.parametrize("stage", ["nurture", "backlog", "cold", "closed_lost", "not_a_fit"])
async def test_a_nurture_backlog_cold_or_lost_deal_pauses_nobody(db_session, stage):
    rep, on_deal, colleague, _ = await _account_with(db_session, stage)
    assert deal_people.PARKED_DEAL_STAGES == ("on_hold", "p_on_hold") and stage not in deal_people.PARKED_DEAL_STAGES
    assert await deal_people.paused(db_session, [on_deal, colleague]) == set()
    for how in PATHS.values():
        assert (await _check(db_session, rep, colleague, **how)).reason != REASON


@pytest.mark.parametrize("stage", ["reprospect", "discovery_scheduled", "demo_scheduled", "commercial_negotiation"])
async def test_an_open_deal_is_not_this_rules_and_its_owner_still_reaches_the_people_on_it(db_session, stage):
    """Open deals keep their own rules (the owner's waiver, the 12 Nov discovery rule): only On hold pauses the account."""
    rep, on_deal, colleague, _ = await _account_with(db_session, stage)
    assert await deal_people.paused(db_session, [on_deal, colleague]) == set()
    for person in (on_deal, colleague):
        found = await _check(db_session, rep, person)
        assert found.ok is True and found.reason is None


async def test_another_account_and_a_deleted_on_hold_deal_pause_nobody(db_session):
    rep, on_deal, colleague, deal = await _account_with(db_session, "on_hold")
    elsewhere = await make_prospect(db_session, await make_account(db_session, name="Elsewhere", assigned_to_id=rep), assigned_to_id=rep, title="VP Services")
    assert await deal_people.paused(db_session, [on_deal, colleague, elsewhere]) == {on_deal, colleague}
    await db_session.execute(text("UPDATE deals SET deleted_at = now() WHERE id = :id"), {"id": deal})
    assert await deal_people.paused(db_session, [on_deal, colleague]) == set() and await deal_people.paused(db_session, []) == set()


@pytest.mark.parametrize(("here", "deal_in", "stage"), [("sales", "sales", "on_hold"), ("partner", "partner", "p_on_hold"), ("sales", "partner", "p_on_hold"), ("partner", "sales", "on_hold")])
async def test_it_pauses_in_sales_and_in_partnerships_and_across_them(db_session, here, deal_in, stage):
    """Suppression looks across both workspaces (46.4). Partnerships' own On hold is p_on_hold."""
    rep, on_deal, colleague, _ = await _account_with(db_session, stage, deal_workspace=deal_in)
    workspace.scope(db_session, here)
    assert await deal_people.paused(db_session, [on_deal, colleague]) == {on_deal, colleague}
    assert (await _check(db_session, rep, colleague, reviewed=True, is_admin=True)).reason == REASON


@pytest.mark.parametrize("stage", ["p_lost", "p_dormant", "p_not_a_fit", "p_pilot_live"])
async def test_no_other_partner_stage_pauses_the_account(db_session, stage):
    _, on_deal, colleague, _ = await _account_with(db_session, stage, deal_workspace="partner")
    assert await deal_people.paused(db_session, [on_deal, colleague]) == set()


# A campaign already running: the step is held when it comes due, the campaign is never ended, and it comes back when the deal leaves On hold.


async def _park(session, contact, stage: str = "on_hold"):
    """A deal at the person's account; the person isn't on it."""
    person = await session.get(ProspectRecord, contact)
    deal = await make_deal(session, person.company_id, name="Running - Beacon", stage=stage, created_at=moment() - timedelta(days=30))
    await session.flush()
    return deal


async def _still_running(session, draft) -> None:
    enrollment = await session.get(EnrollmentRecord, draft.enrollment_id, populate_existing=True)
    run = await session.get(RunRecord, draft.run_id, populate_existing=True)
    assert enrollment.status == "active" and run.status in ("waiting", "scheduled")


async def test_an_approved_email_at_an_on_hold_account_is_held_with_the_note_and_the_campaign_goes_on(db_session, gmail):
    rep, contact, enrollment = await scene(db_session)
    draft = await approved(db_session, rep, contact, moment())
    await _park(db_session, contact)
    assert (await tick(db_session, gmail, moment()))["sent"] == 0 and gmail.sent == []
    await fresh(db_session, draft)
    assert (draft.status, draft.delivery_state, draft.reason_code, draft.reason_text) == ("held", delivery.NEEDS_YOU, fit_hold.CODE, NOTE)
    assert fit_hold.reason(NOTE) == REASON and not fit_hold.is_account_level(NOTE)
    assert await fit_hold.notes_for(db_session, [enrollment.id]) == {enrollment.id: NOTE} and await deal_people.paused_enrollments(db_session, []) == set()
    await _still_running(db_session, draft)
    assert (await tick(db_session, gmail, moment() + timedelta(minutes=1)))["sent"] == 0  # another minute changes nothing


async def test_approving_a_draft_at_an_on_hold_account_is_refused_with_the_note(db_session, gmail):
    rep, contact, _ = await scene(db_session)
    draft = await written(db_session, contact, "Hello Dana", "Quick question")
    await _park(db_session, contact)
    with pytest.raises(Exception, match="on-hold deal"):
        await actions.approve(db_session, rep, draft.id, moment())
    assert (await tick(db_session, gmail, moment()))["sent"] == 0


@pytest.mark.parametrize("stage", ["nurture", "backlog", "cold", "reprospect"])
async def test_an_email_at_an_account_with_any_other_deal_still_goes(db_session, gmail, stage):
    rep, contact, _ = await scene(db_session)
    await approved(db_session, rep, contact, moment())
    await _park(db_session, contact, stage)
    assert (await tick(db_session, gmail, moment()))["sent"] == 1


@pytest.mark.parametrize("to_stage", ["reprospect", "closed_lost"])
async def test_when_the_deal_leaves_on_hold_the_step_goes_back_to_the_rep_to_approve_and_then_it_sends(db_session, gmail, to_stage):
    rep, contact, _ = await scene(db_session)
    draft = await approved(db_session, rep, contact, moment())
    deal = await _park(db_session, contact)
    await tick(db_session, gmail, moment())
    await db_session.execute(text("UPDATE deals SET stage = :stage WHERE id = :id"), {"stage": to_stage, "id": deal})
    await tick(db_session, gmail, moment() + timedelta(minutes=1))  # the next minute's release: nobody presses anything
    await fresh(db_session, draft)
    assert (draft.status, draft.delivery_state, draft.hold_reason, draft.approved_at) == ("draft", None, None, None)  # back in Review, to approve again
    await actions.approve(db_session, rep, draft.id, moment() + timedelta(minutes=2))
    assert (await tick(db_session, gmail, moment() + timedelta(minutes=3)))["sent"] == 1


async def test_a_linkedin_connect_at_an_on_hold_account_isnt_served_and_is_held(db_session):
    rep = await rep_actor(db_session)
    draft = await linkedin_approved(db_session, rep)
    await _park(db_session, draft.contact_id)
    assert await queue.next_items(db_session, rep.user_id, 10, WORKING) == []
    assert (await _item(db_session, draft.id)).status == "cancelled"
    await fresh(db_session, draft)
    assert draft.status == "held" and draft.reason_text == NOTE
    await _still_running(db_session, draft)


async def test_the_on_hold_refusal_wins_over_the_own_mailbox_one_and_the_own_mailbox_one_still_applies_after_it(db_session):
    """An admin who doesn't work the prospect: at an on-hold account the on-hold words come first; elsewhere the email would leave from their own mailbox."""
    rep, _, held, _ = await _account_with(db_session, "on_hold")
    admin = await make_user(db_session, role="admin", name="Ann Admin")
    free = await make_prospect(db_session, await make_account(db_session, name="Free Co"), first_name="Fay")
    await db_session.commit()
    for here in ("sales", "partner"):
        workspace.scope(db_session, here)
        assert (await _check(db_session, admin, held, reviewed=True, is_admin=True)).reason == REASON
        assert (await _check(db_session, admin, free, reviewed=True, is_admin=True)).reason == rules.OWN_MAILBOX
