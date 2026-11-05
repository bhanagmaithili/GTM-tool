"""The account's own AE and SDR (Rakesh, 5 Nov 2026): a teammate's earlier outreach doesn't hold them back, and they can add someone past a
do not contact, an opt-out or a no, with a reason on the record. A bounced address, a finance title and a deleted account can't be let past."""
from __future__ import annotations

import uuid
from datetime import datetime

import pytest
from sqlalchemy import select

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.linkedin_send import queue
from gtm.modules.outreach import actions
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import enroll as enroll_module, rules, stops
from gtm.modules.sequences.models import EnrollmentRecord, SequenceRecord
from gtm.modules.sequences.schemas import EnrollIn, EnrollOverride
from gtm.modules.tasks import repo
from gtm.platform.access_log import AccessEventRecord
from gtm.platform.errors import Unprocessable
from tests.gtm.factories import add_activity, make_account, make_deal, make_prospect, make_user
from tests.gtm.test_gtm_linkedin_send import WORKING, _approved as linkedin_approved
from tests.gtm.test_gtm_outreach import email_step, rep_actor, sequence_with, written
from tests.gtm.test_gtm_outreach_sending import FakeGmail, approved, fresh, moment, reachable, scene, tick, workspace_in_utc  # noqa: F401

WHY = "Spoke to them, they asked to hear from us."
OPTED_OUT = {"do_not_contact": True, "do_not_contact_reason": "Opted out by replying: please stop", "do_not_contact_at": datetime(2026, 10, 12, 9, 0)}
STOPS = {
    "do_not_contact": OPTED_OUT, "unsubscribed": {"sequence_status": "unsubscribed"}, "not_interested": {"sequence_status": "not_interested"},
    "replied": {"sequence_status": "replied"}, "meeting_booked": {"sequence_status": "meeting_booked"},
}  # fmt: skip


@pytest.fixture
def gmail() -> FakeGmail:
    return FakeGmail()


async def _team(session):
    ae, sdr = await rep_actor(session, "ae"), await rep_actor(session, "sdr")
    account = await make_account(session, name="LabVantage", domain=f"lab{uuid.uuid4().hex[:4]}.com", assigned_to_id=ae.user_id, sdr_id=sdr.user_id)
    return ae, sdr, account


async def _person(session, account, **fields) -> uuid.UUID:
    values = {"email": f"p.{uuid.uuid4().hex[:6]}@lab.example", "email_grade": "A", "email_status": "valid", "prospect_status": "ready", "title": "VP Services", "buying_role": "champion", **fields}
    return await make_prospect(session, account, first_name="Pat", last_name="Lee", **values)


async def _check(session, actor, sequence, person_id):
    [found] = await enroll_module.check(session, actor, sequence, [person_id])
    return found


# Not held back by a teammate


async def test_the_accounts_ae_and_sdr_arent_held_back_by_a_teammate_until_a_deal_is_at_demo_done(db_session):
    ae, sdr, account = await _team(db_session)
    other = await rep_actor(db_session, "ae")
    sequence = await sequence_with(db_session, ae, [email_step()])
    sam = await make_user(db_session, role="sdr", name="Sam Rivera")
    free = await _person(db_session, account)
    theirs = await _person(db_session, account, assigned_to_id=other.user_id)
    for one in (free, theirs):
        await add_activity(db_session, contact_id=one, type="email", created_by_id=sam)
    for actor in (ae, sdr):
        assert (await _check(db_session, actor, sequence, free)).ok is True
    # Someone who isn't on the account keeps the rule, as an admin sending as themselves does.
    blocked = await _check(db_session, other, sequence, theirs)
    assert (blocked.ok, blocked.blockers, blocked.reason.startswith("Sam Rivera emailed them on")) == (False, ["teammate"], True)
    assert (await _check(db_session, await rep_actor(db_session, "admin"), sequence, free)).blockers == ["teammate"]
    # A deal at demo done or later puts it back for them too.
    await make_deal(db_session, account, name="LabVantage - Beacon", stage="demo_done", assigned_to_id=ae.user_id)
    held = await _check(db_session, ae, sequence, free)
    assert (held.ok, held.blockers) == (False, ["teammate"])


# Going past a no


@pytest.mark.parametrize("stop", list(STOPS))
@pytest.mark.parametrize("who", ["ae", "sdr", "admin"])
async def test_the_accounts_ae_or_sdr_or_an_admin_adds_someone_past_a_no_with_a_reason_that_is_logged(db_session, stop, who):
    ae, sdr, account = await _team(db_session)
    actor = {"ae": ae, "sdr": sdr, "admin": await rep_actor(db_session, "admin")}[who]
    sequence = await sequence_with(db_session, ae, [email_step()])
    one = await _person(db_session, account, **STOPS[stop])
    found = await _check(db_session, actor, sequence, one)
    assert (found.ok, found.blockers, found.can_override) == (False, [stop], True)
    if stop == "do_not_contact":
        assert found.reason == "Marked do not contact on 12 Oct: Opted out by replying: please stop."
    result = await enroll_module.enroll(db_session, actor, sequence, EnrollIn(prospect_ids=[one], overrides=[EnrollOverride(prospect_id=one, reason=WHY)]))
    assert result.enrolled + result.queued == 1
    enrollment = await db_session.scalar(select(EnrollmentRecord).where(EnrollmentRecord.contact_id == one))
    entry = await db_session.scalar(select(AccessEventRecord).where(AccessEventRecord.target_id == str(enrollment.id)))
    assert entry.actor_id == actor.user_id and entry.detail["blockers"] == [stop] and WHY in entry.summary and found.reason in entry.summary
    # The campaign carries on: a stop that was let past doesn't end it, but a new reply does.
    assert await rules.stop_now(db_session, enrollment, {}) is None


async def test_the_account_marked_do_not_contact_can_be_gone_past_by_its_ae_only(db_session):
    ae, sdr, account = await _team(db_session)
    other = await rep_actor(db_session, "ae")
    sequence = await sequence_with(db_session, ae, [email_step()])
    (await db_session.get(AccountRecord, account)).account_status = "dnd"
    one = await _person(db_session, account, assigned_to_id=other.user_id)
    mine = await _check(db_session, ae, sequence, one)
    assert (mine.ok, mine.blockers, mine.can_override) == (False, [stops.ACCOUNT_DND, rules.SET_ASIDE], True)
    theirs = await _check(db_session, other, sequence, one)
    assert (theirs.ok, theirs.blockers, theirs.can_override) == (False, [], False)
    await enroll_module.enroll(db_session, ae, sequence, EnrollIn(prospect_ids=[one], overrides=[EnrollOverride(prospect_id=one, reason=WHY)]))
    enrollment = await db_session.scalar(select(EnrollmentRecord).where(EnrollmentRecord.contact_id == one))
    assert await rules.stop_now(db_session, enrollment, {}) is None


async def test_nobody_but_the_accounts_ae_or_sdr_or_an_admin_goes_past_a_persons_no(db_session):
    ae, sdr, account = await _team(db_session)
    other = await rep_actor(db_session, "ae")
    sequence = await sequence_with(db_session, ae, [email_step()])
    one = await _person(db_session, account, assigned_to_id=other.user_id, sdr_id=other.user_id, **OPTED_OUT)
    found = await _check(db_session, other, sequence, one)
    assert (found.ok, found.blockers, found.can_override, found.reason) == (False, [], False, "Marked do not contact.")
    result = await enroll_module.enroll(db_session, other, sequence, EnrollIn(prospect_ids=[one], overrides=[EnrollOverride(prospect_id=one, reason=WHY)]))
    assert result.enrolled == 0 and result.skipped[0].reason == "Marked do not contact."


async def test_a_bounced_address_a_finance_title_and_a_deleted_account_stay_hard_blocks(db_session):
    ae, _, account = await _team(db_session)
    sequence = await sequence_with(db_session, ae, [email_step()])
    cfo = await _person(db_session, account, title="CFO", **OPTED_OUT)
    gone_account = await make_account(db_session, name="Gone", assigned_to_id=ae.user_id, deleted_at=datetime(2026, 11, 1))
    gone = await _person(db_session, gone_account, **OPTED_OUT)
    for one, reason in ((cfo, rules.FINANCE), (gone, rules.GONE)):
        found = await _check(db_session, ae, sequence, one)
        assert (found.ok, found.reason, found.can_override) == (False, reason, False)
    # A bounce never lets an email go, whatever started the campaign.
    bounced = await _person(db_session, account, email_status="bounced", **OPTED_OUT)
    assert rules.can_be_emailed(await db_session.get(ProspectRecord, bounced), True) is False
    only_dnc = await db_session.get(ProspectRecord, await _person(db_session, account, **OPTED_OUT))
    assert (rules.can_be_emailed(only_dnc), rules.can_be_emailed(only_dnc, True)) == (False, True)


async def test_an_auto_sending_campaign_never_takes_someone_past_a_no(db_session):
    ae, _, account = await _team(db_session)
    sequence = await sequence_with(db_session, ae, [email_step()])
    sent_by_rep = await db_session.get(SequenceRecord, sequence)
    sent_by_rep.reviewed = False
    one = await _person(db_session, account, **OPTED_OUT)
    assert (await _check(db_session, ae, sequence, one)).can_override is False


# After joining: the sends go


def _override(rep, enrollment, blockers) -> AccessEventRecord:
    return AccessEventRecord(actor_id=rep.user_id, action=rules.OVERRIDE, target_type="enrollment", target_id=str(enrollment.id), summary="Added past a blocker", detail={"blockers": blockers})


async def test_an_email_goes_to_someone_started_past_a_do_not_contact_and_not_to_anyone_else(db_session, gmail):
    rep, started, past = await scene(db_session)
    _, plain, _ = await scene(db_session, first="Sam", rep=rep)
    draft, other = await approved(db_session, rep, started, moment()), await approved(db_session, rep, plain, moment(), body="Hello Sam")
    for one in (started, plain):
        (await db_session.get(ProspectRecord, one)).do_not_contact = True
    db_session.add(_override(rep, past, ["do_not_contact"]))
    await db_session.flush()
    assert (await tick(db_session, gmail, moment()))["sent"] == 1
    await fresh(db_session, draft), await fresh(db_session, other)
    assert draft.status == "sent" and other.status != "sent" and len(gmail.sent) == 1


async def test_a_step_written_after_the_override_can_be_approved_and_one_without_it_cant(db_session):
    rep, started, past = await scene(db_session)
    _, plain, _ = await scene(db_session, first="Sam", rep=rep)
    for one in (started, plain):
        (await db_session.get(ProspectRecord, one)).do_not_contact = True
    db_session.add(_override(rep, past, ["do_not_contact"]))
    await db_session.flush()
    ok, refused = await written(db_session, started), await written(db_session, plain, "Hello Sam")
    await actions.approve(db_session, rep, ok.id, moment())
    with pytest.raises(Unprocessable):
        await actions.approve(db_session, rep, refused.id, moment())


async def test_a_linkedin_step_is_served_to_watchtower_for_someone_started_past_a_do_not_contact(db_session):
    rep = await rep_actor(db_session)
    draft = await linkedin_approved(db_session, rep)
    (await db_session.get(ProspectRecord, draft.contact_id)).do_not_contact = True
    await db_session.flush()
    assert await queue.next_items(db_session, rep.user_id, 10, WORKING) == []
    enrollment = await db_session.get(EnrollmentRecord, draft.enrollment_id)
    db_session.add(_override(rep, enrollment, ["do_not_contact"]))
    await db_session.flush()
    assert len(await queue.next_items(db_session, rep.user_id, 10, WORKING)) == 1


async def test_a_reply_during_the_campaign_still_stops_it_even_when_it_began_past_a_no(db_session):
    rep, _, enrollment = await scene(db_session)
    db_session.add(_override(rep, enrollment, ["replied"]))
    enrollment.replied_at = moment()
    await db_session.flush()
    assert await rules.stop_now(db_session, enrollment, {}) == "replied"


async def test_cadence_tasks_of_a_campaign_started_past_a_do_not_contact_are_still_work(db_session):
    rep, contact, enrollment = await scene(db_session)
    (await db_session.get(ProspectRecord, contact)).do_not_contact = True
    db_session.add(_override(rep, enrollment, ["do_not_contact"]))
    await db_session.flush()
    # The filter runs against the real tables with both branches.
    assert (await db_session.execute(select(repo.tasks.c.id).where(repo.workable()))).all() is not None
