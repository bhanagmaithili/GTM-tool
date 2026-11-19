"""A call step and the person's number (R3.3, Rakesh 20 Nov 2026): a number marked wrong was marked once, but the campaign never read the mark, so the rep
was asked to dial it again at the next call step. Now a call step is skipped for someone with no number or a wrong one, and comes back when a number does."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import select, text

from app.models.contact import Contact
from app.models.user import User
from app.services.contact_update import apply_contact_update
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.prospects.vocabulary import NEW_NUMBER_ACTION, WRONG_NUMBER
from gtm.modules.sequences import engine, phone_steps
from gtm.modules.sequences.conditions import condition_holds
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord, StepRecord
from tests.gtm.factories import bearer, token_for
from tests.gtm.test_gtm_outreach import call_step, company_for, email_step, enrolled, now, person, rep_actor, sequence_with

GOOD = "+1 415 555 0100"


async def _runs(session, enrollment) -> list[tuple[int, str, str, str | None]]:
    rows = (await session.scalars(select(RunRecord).where(RunRecord.enrollment_id == enrollment.id).order_by(RunRecord.step_number).execution_options(populate_existing=True))).all()
    return [(run.step_number, run.kind, run.status, run.outcome) for run in rows]


async def _open_tasks(session, contact) -> list[str]:
    rows = await session.execute(text("SELECT coalesce(recommended_action, source) FROM tasks WHERE entity_id = :id AND status = 'open' ORDER BY created_at"), {"id": contact})
    return [row[0] for row in rows]


async def _scene(session, steps, **fields):
    rep = await rep_actor(session, "sdr")
    company = await company_for(session, rep)
    contact = await person(session, rep, company, "Dana", sdr_id=rep.user_id, **fields)
    sequence = await sequence_with(session, rep, steps)
    return rep, contact, await enrolled(session, rep, sequence, contact)


async def test_a_call_step_is_written_only_for_someone_with_a_number_that_isnt_known_wrong(db_session):
    _, _, dialled = await _scene(db_session, [call_step(), email_step(1)], phone=GOOD)
    assert await _runs(db_session, dialled) == [(1, "call", "waiting", None)]
    _, _, wrong = await _scene(db_session, [call_step(), email_step(1)], phone=GOOD, phone_status="invalid")
    assert await _runs(db_session, wrong) == [(1, "call", "skipped", "no_phone"), (2, "email", "waiting", None)]
    _, _, none = await _scene(db_session, [call_step(), email_step(1)])
    assert await _runs(db_session, none) == [(1, "call", "skipped", "no_phone"), (2, "email", "waiting", None)]


def test_a_steps_own_has_a_phone_condition_reads_the_wrong_number_mark():
    step = StepRecord(kind="task", condition="has_phone")
    assert condition_holds(step, ProspectRecord(phone=GOOD, phone_status="unknown")) is True
    assert condition_holds(step, ProspectRecord(phone=GOOD, phone_status="invalid")) is False
    assert condition_holds(step, ProspectRecord(phone=" ", phone_status="unknown")) is False


async def test_marking_the_number_wrong_skips_the_calls_still_waiting_and_a_new_number_brings_the_call_back(db_session, api):
    rep, contact, enrollment = await _scene(db_session, [call_step(), email_step(1), call_step(2)], phone=GOOD)
    assert await _runs(db_session, enrollment) == [(1, "call", "waiting", None)]
    await db_session.commit()

    # The rep marks it wrong from the person's page (no step ticked): once.
    await apply_contact_update(db_session, await db_session.get(User, rep.user_id), await db_session.get(Contact, contact), {
        "call_status": "attempted", "call_disposition": WRONG_NUMBER, "call_notes": None, "call_last_at": datetime(2026, 11, 20, 10),
    })  # fmt: skip
    assert (await db_session.scalar(select(ProspectRecord).where(ProspectRecord.id == contact).execution_options(populate_existing=True))).phone_status == "invalid"
    # The call that waited on that number is skipped, its task is gone, and the campaign is on its email. Only the ask for a new number is left.
    assert await _runs(db_session, enrollment) == [(1, "call", "skipped", "no_phone"), (2, "email", "waiting", None)]
    assert await _open_tasks(db_session, contact) == [NEW_NUMBER_ACTION]
    # The email goes; the next call step is skipped too, without anyone marking anything again, and the campaign finishes.
    email = await db_session.scalar(select(RunRecord).where(RunRecord.enrollment_id == enrollment.id, RunRecord.step_number == 2))
    await engine.advance(db_session, email, status="sent", at=now())
    assert (await _runs(db_session, enrollment))[2] == (3, "call", "skipped", "no_phone")

    # Not running any more, so nothing comes back for it.
    assert await phone_steps.number_found(db_session, contact, now()) == 0


async def test_a_new_number_brings_back_the_latest_skipped_call_once_and_the_campaign_carries_on(db_session, api):
    rep, contact, enrollment = await _scene(db_session, [call_step(), call_step(1), email_step(1), email_step(3)], phone=GOOD, phone_status="invalid")
    assert await _runs(db_session, enrollment) == [(1, "call", "skipped", "no_phone"), (2, "call", "skipped", "no_phone"), (3, "email", "waiting", None)]
    await db_session.commit()

    saved = await db_session.get(ProspectRecord, contact)
    fixed = await api.patch(f"/api/v2/prospects/{contact}", json={"version": saved.version, "phone": "+1 415 555 0199"}, headers=bearer(token_for(rep.user_id, "sdr")))
    assert fixed.status_code == 200, fixed.text

    # The latest call they missed, not both: one card, due now, with its task and its script.
    assert await _runs(db_session, enrollment) == [(1, "call", "skipped", "no_phone"), (2, "call", "waiting", None), (3, "email", "waiting", None)]
    back = await db_session.scalar(select(RunRecord).where(RunRecord.enrollment_id == enrollment.id, RunRecord.step_number == 2).execution_options(populate_existing=True))
    assert back.task_id is not None and back.due_at <= now()
    assert await db_session.scalar(select(OutreachDraftRecord.id).where(OutreachDraftRecord.run_id == back.id, OutreachDraftRecord.status == "draft")) is not None
    # Asking again changes nothing.
    assert await phone_steps.number_found(db_session, contact, now()) == 0
    # The call is made: it ends by itself, and the campaign stays where it was, on its email, with nothing written twice.
    assert await engine.complete_task(db_session, back.task_id, contact_id=contact) is True
    assert await _runs(db_session, enrollment) == [(1, "call", "skipped", "no_phone"), (2, "call", "done", None), (3, "email", "waiting", None)]
    assert (await db_session.scalar(select(EnrollmentRecord).where(EnrollmentRecord.id == enrollment.id).execution_options(populate_existing=True))).current_step == 3


async def test_a_lookup_that_finds_no_number_says_so_once_and_stops_asking_the_rep(db_session):
    rep, contact, enrollment = await _scene(db_session, [email_step(), call_step(1)], phone=GOOD)
    await db_session.commit()
    await apply_contact_update(db_session, await db_session.get(User, rep.user_id), await db_session.get(Contact, contact), {
        "call_status": "attempted", "call_disposition": WRONG_NUMBER, "call_notes": None, "call_last_at": datetime(2026, 11, 20, 10),
    })  # fmt: skip
    assert NEW_NUMBER_ACTION in await _open_tasks(db_session, contact)

    assert await phone_steps.still_no_number(db_session, contact, now()) is True

    assert NEW_NUMBER_ACTION not in await _open_tasks(db_session, contact)
    notes = (await db_session.execute(text("SELECT content FROM activities WHERE contact_id = :id AND type = 'note' AND source = 'system'"), {"id": contact})).scalars().all()
    assert notes == [phone_steps.NOT_FOUND_NOTE]
    # Someone who has a number is never told there is none.
    _, other, _ = await _scene(db_session, [email_step()], phone=GOOD)
    assert await phone_steps.still_no_number(db_session, other, now()) is False
