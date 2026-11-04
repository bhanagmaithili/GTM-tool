"""Restarting the campaigns a wrong-number DND ended (gtm/tools/restart_wrong_number_campaigns.py): at the stopped step, only for the rep to approve."""
from __future__ import annotations

import json
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select, text

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import engine
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord, SequenceRecord
from gtm.platform.identity import UserRecord
from gtm.platform.types import utc_now_naive
from gtm.tools import restart_wrong_number_campaigns as tool
from tests.gtm.test_gtm_outreach import enrolled, sequence_with
from tests.gtm.test_gtm_outreach_sending import FakeGmail, moment, new_step, reachable, reply_step, scene, tick, workspace_in_utc  # noqa: F401

_d = OutreachDraftRecord


@pytest.fixture
def gmail() -> FakeGmail:
    return FakeGmail()


async def _at_step_two(session, enrollment) -> None:
    """Step 1 went, so the campaign is waiting on step 2."""
    first = await session.scalar(select(RunRecord).where(RunRecord.enrollment_id == enrollment.id, RunRecord.step_number == 1))
    await engine.advance(session, first, status="sent", at=utc_now_naive() - timedelta(days=5))
    await session.flush()
    assert enrollment.current_step == 2


async def _wrong_number(session, enrollment, *, call_at=None, stop: str = "do_not_contact", ended_at=None) -> None:
    """A wrong-number call made them DND, which ended the campaign; restore_wrong_number_dnd.py has since put them back."""
    call_at = call_at or utc_now_naive() - timedelta(days=3)
    call = uuid.uuid4()
    await session.execute(text("INSERT INTO activities (id, type, source, contact_id, metadata, created_at) VALUES (:id, 'call', 'manual', :c, CAST(:m AS jsonb), :at)"),
                          {"id": call, "c": enrollment.contact_id, "m": json.dumps({"call_disposition": "wrong_number"}), "at": call_at})  # fmt: skip
    await engine.end(session, enrollment, stop, now=ended_at or call_at + timedelta(minutes=1))
    await session.execute(text("INSERT INTO activities (id, type, source, contact_id, content, metadata, created_at) VALUES (:id, 'note', 'system', :c, 'Do not contact removed', CAST(:m AS jsonb), :at)"),
                          {"id": uuid.uuid4(), "c": enrollment.contact_id, "m": json.dumps({"event": tool.RESTORED, "call_id": str(call)}), "at": utc_now_naive() - timedelta(hours=1)})  # fmt: skip
    await session.flush()


async def _ended_at_step_two(session):
    rep, contact, enrollment = await scene(session, [new_step(), reply_step(2), reply_step(3)])
    await _at_step_two(session, enrollment)
    await _wrong_number(session, enrollment)
    return rep, contact, enrollment


def _of(items, enrollment) -> tool.Restart | None:
    return next((item for item in items if item.enrollment_id == enrollment.id), None)


async def test_it_carries_on_at_the_stopped_step_with_its_spacing_and_waits_for_the_rep(db_session, gmail):
    rep, contact, enrollment = await _ended_at_step_two(db_session)
    # The dry run changes nothing.
    items, lines = await tool.run(db_session, apply=False)
    assert _of(items, enrollment).step == 2 and _of(items, enrollment).left_out is None and "Would restart: 1" in lines[1]
    assert (await db_session.get(EnrollmentRecord, enrollment.id, populate_existing=True)).status == "stopped"
    before = utc_now_naive()
    items, lines = await tool.run(db_session, apply=True)
    assert "Restarted: 1. Left as is: 0." in lines[1] and any(f"{contact}" in line and "step 2 of 3" in line for line in lines)
    enrollment = await db_session.get(EnrollmentRecord, enrollment.id, populate_existing=True)
    assert (enrollment.status, enrollment.stop_reason, enrollment.current_step) == ("active", None, 2)
    run = await db_session.scalar(select(RunRecord).where(RunRecord.enrollment_id == enrollment.id, RunRecord.status == "waiting"))
    # Step 2's own two working days from now, not due at once, and not step 1 again.
    assert run.step_number == 2 and run.due_at >= before + timedelta(days=1)
    draft = await db_session.scalar(select(_d).where(_d.run_id == run.id))
    assert draft.status == "draft" and draft.approved_at is None
    # Nothing goes by itself, however long it waits.
    assert (await tick(db_session, gmail, moment(days=14)))["sent"] == 0 and gmail.sent == []
    note = await db_session.scalar(text("SELECT content FROM activities WHERE contact_id = :c AND metadata->>'event' = :e"), {"c": contact, "e": tool.RESTARTED})
    assert "carries on at step 2" in note
    # Run again, there's nothing left to do.
    assert _of((await tool.run(db_session, apply=True))[0], enrollment) is None


async def test_only_campaigns_the_wrong_number_ended_are_looked_at(db_session):
    _, _, other_reason = await scene(db_session, [new_step(), reply_step(2)])
    await _wrong_number(db_session, other_reason, stop="not_interested")
    _, _, before_the_call = await scene(db_session, [new_step(), reply_step(2)])
    call_at = utc_now_naive() - timedelta(days=3)
    await _wrong_number(db_session, before_the_call, call_at=call_at, ended_at=call_at - timedelta(days=1))
    _, _, never_restored = await scene(db_session, [new_step(), reply_step(2)])
    await engine.end(db_session, never_restored, "do_not_contact")
    items = await tool.find(db_session)
    assert all(_of(items, enrollment) is None for enrollment in (other_reason, before_the_call, never_restored))


async def test_each_skip_rule_leaves_the_campaign_ended_and_says_why(db_session):
    cases = {}
    rep, contact, cases["replied"] = await _ended_at_step_two(db_session)
    cases["replied"].replied_at = utc_now_naive()
    _, contact, cases["unsubscribed"] = await _ended_at_step_two(db_session)
    (await db_session.get(ProspectRecord, contact)).sequence_status = "unsubscribed"
    _, contact, cases["do not contact"] = await _ended_at_step_two(db_session)
    (await db_session.get(ProspectRecord, contact)).do_not_contact = True
    rep, contact, cases["another campaign"] = await _ended_at_step_two(db_session)
    await enrolled(db_session, rep, await sequence_with(db_session, rep, [new_step()], name="Another"), contact)
    _, contact, cases["not a fit"] = await _ended_at_step_two(db_session)
    (await db_session.get(AccountRecord, (await db_session.get(ProspectRecord, contact)).company_id)).account_status = "not_a_fit"
    _, contact, cases["rejected"] = await _ended_at_step_two(db_session)
    (await db_session.get(ProspectRecord, contact)).prospect_status = "rejected"
    _, _, cases["archived"] = await _ended_at_step_two(db_session)
    sequence = await db_session.get(SequenceRecord, cases["archived"].sequence_id)
    sequence.status, sequence.archived_at = "archived", utc_now_naive()
    _, _, cases["sends by itself"] = await _ended_at_step_two(db_session)
    (await db_session.get(SequenceRecord, cases["sends by itself"].sequence_id)).reviewed = False
    rep, _, cases["rep gone"] = await _ended_at_step_two(db_session)
    (await db_session.get(UserRecord, rep.user_id)).is_active = False
    rep, contact, cases["meeting"] = await _ended_at_step_two(db_session)
    (await db_session.get(ProspectRecord, contact)).sequence_status = "meeting_booked"
    await db_session.flush()

    items, lines = await tool.run(db_session, apply=True)
    why = {name: _of(items, enrollment).left_out for name, enrollment in cases.items()}
    assert why == {
        "replied": "replied", "unsubscribed": "opted out", "do not contact": "do not contact", "another campaign": "enrolled in another campaign since",
        "not a fit": "at a Not a fit account, or rejected", "rejected": "at a Not a fit account, or rejected", "archived": "the campaign is archived or not live",
        "sends by itself": "the campaign sends by itself, not through Review & send", "rep gone": "the rep is gone", "meeting": "meeting booked",
    }  # fmt: skip
    for enrollment in cases.values():
        assert (await db_session.get(EnrollmentRecord, enrollment.id, populate_existing=True)).status == "stopped"
    assert "Restarted: 0. Left as is: 10." in lines[1] and "  Why left as is:" in lines


async def test_someone_who_emailed_in_since_stays_ended(db_session):
    _, contact, enrollment = await _ended_at_step_two(db_session)
    email = (await db_session.get(ProspectRecord, contact)).email
    await db_session.execute(text("INSERT INTO activities (id, type, source, contact_id, email_from, created_at) VALUES (:id, 'email', 'gmail', :c, :f, :at)"), {"id": uuid.uuid4(), "c": contact, "f": email.upper(), "at": utc_now_naive()})
    assert _of(await tool.find(db_session), enrollment).left_out == "emailed in since it ended"


async def test_the_report_counts_by_rep_and_by_campaign(db_session):
    _, _, enrollment = await _ended_at_step_two(db_session)
    lines = tool.report(await tool.find(db_session), applied=False)
    assert lines.index("  By rep:") < lines.index("  By campaign:")
    assert "    Ada Rep: 1 to restart, 0 left as is" in lines and "    Campaign: 1 to restart, 0 left as is" in lines
    assert any(str(enrollment.contact_id) in line and "step 2 of 3, rep Ada Rep" in line for line in lines)
