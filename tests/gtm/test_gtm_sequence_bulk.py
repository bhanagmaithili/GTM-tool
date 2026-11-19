"""Several people taken out of a sequence, or moved to another, in one go (Rakesh, 14 Nov 2026). A move ends the old enrollment as taken
out, never finished; the person starts the other sequence at step 1 with the same rep; anyone it won't take stays untouched."""
from __future__ import annotations

from datetime import date, timedelta

import pytest
from sqlalchemy import select

from gtm.modules.outreach import capacity
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.sequences import bulk, removal, rules, views
from gtm.modules.sequences.bulk_schemas import PeopleBulkIn, PeopleMoveIn
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord
from gtm.platform.access_log import AccessEventRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Unprocessable
from tests.gtm.factories import make_user
from tests.gtm.test_gtm_outreach import company_for, email_step, enrolled, person, rep_actor, sequence_with

_e = EnrollmentRecord


async def _fresh(session, enrollment_id) -> EnrollmentRecord:
    return await session.scalar(select(_e).where(_e.id == enrollment_id).execution_options(populate_existing=True))


async def _in(session, contact, sequence) -> EnrollmentRecord | None:
    return await session.scalar(select(_e).where(_e.contact_id == contact, _e.sequence_id == sequence).order_by(_e.enrolled_at.desc()).execution_options(populate_existing=True).limit(1))


async def _two_campaigns(session):
    rep = await rep_actor(session)
    company = await company_for(session, rep)
    old = await sequence_with(session, rep, [email_step(), email_step(2)], name="First touch")
    new = await sequence_with(session, rep, [email_step(), email_step(3), email_step(3)], name="Second look")
    return rep, company, old, new


async def test_several_are_taken_out_at_once_and_it_is_logged(db_session):
    rep, company, old, _new = await _two_campaigns(db_session)
    dana, mo, kim = [await person(db_session, rep, company, name) for name in ("Dana", "Mo", "Kim")]
    rows = [await enrolled(db_session, rep, old, who) for who in (dana, mo, kim)]

    result = await bulk.take_out(db_session, rep, old, PeopleBulkIn(enrollment_ids=[rows[0].id, rows[1].id]))

    assert (result.done, result.left) == (2, [])
    assert [(await _fresh(db_session, row.id)).status for row in rows] == ["removed", "removed", rows[2].status]
    assert (await _fresh(db_session, rows[0].id)).stop_reason == "removed"
    assert await db_session.scalar(select(RunRecord.id).where(RunRecord.enrollment_id == rows[0].id, RunRecord.status.in_(("scheduled", "waiting")))) is None
    logged = await db_session.scalar(select(AccessEventRecord).where(AccessEventRecord.action == bulk.TAKE_OUT))
    assert logged.summary == "Took 2 people out of First touch"
    # Taking them out again changes nothing and says why.
    again = await bulk.take_out(db_session, rep, old, PeopleBulkIn(enrollment_ids=[rows[0].id]))
    assert again.done == 0 and again.left[0].reason == bulk.ALREADY_OUT


async def test_a_move_takes_them_out_of_the_old_one_and_starts_step_one_of_the_new_with_the_same_rep(db_session):
    rep, company, old, new = await _two_campaigns(db_session)
    dana = await person(db_session, rep, company, "Dana")
    was = await enrolled(db_session, rep, old, dana)

    check = await bulk.move_check(db_session, rep, old, PeopleMoveIn(enrollment_ids=[was.id], to_sequence_id=new))
    assert (check.done, check.left, check.to_sequence) == (1, [], "Second look")
    assert (await _fresh(db_session, was.id)).status in ("active", "queued")  # the check changes nothing

    result = await bulk.move(db_session, rep, old, PeopleMoveIn(enrollment_ids=[was.id], to_sequence_id=new))

    assert result.done == 1 and result.left == []
    gone = await _fresh(db_session, was.id)
    assert (gone.status, gone.stop_reason, gone.completed_at) == ("removed", "removed", None)  # taken out, never finished
    now = await _in(db_session, dana, new)
    assert now.status in ("active", "queued") and now.sender_id == was.sender_id and now.moved_from_enrollment_id == was.id
    if now.status == "active":
        first = await db_session.scalar(select(RunRecord).where(RunRecord.enrollment_id == now.id))
        assert first.step_number == 1 and now.current_step == 1
    # Each row says where they went, and where they came from.
    assert (await views.people(db_session, rep, old, None, None)).items[0].moved_note == "Moved to Second look"
    assert (await views.people(db_session, rep, new, None, None)).items[0].moved_note == "Moved from First touch"
    counts = (await views.people(db_session, rep, old, None, None)).counts
    assert (counts.removed, counts.completed) == (1, 0)
    assert (await db_session.scalar(select(AccessEventRecord).where(AccessEventRecord.action == bulk.MOVE))).summary == "Moved 1 people from First touch to Second look"


async def test_with_the_switch_off_a_cool_down_holds_a_move_like_any_enrolment(db_session, monkeypatch):
    monkeypatch.setattr(rules, "MOVE_PASSES", frozenset())
    rep, company, old, new = await _two_campaigns(db_session)
    cooling = await person(db_session, rep, company, "Dana")
    was = await enrolled(db_session, rep, old, cooling)
    (await db_session.get(ProspectRecord, cooling)).cooldown_until = date.today() + timedelta(days=20)
    await db_session.flush()

    result = await bulk.move(db_session, rep, old, PeopleMoveIn(enrollment_ids=[was.id], to_sequence_id=new))

    assert result.done == 0 and "cool-down" in result.left[0].reason
    assert (await _fresh(db_session, was.id)).status == was.status and await _in(db_session, cooling, new) is None


async def test_a_cool_down_does_not_hold_a_move_but_a_do_not_contact_does_and_they_stay_untouched(db_session):
    rep, company, old, new = await _two_campaigns(db_session)
    cooling, opted = await person(db_session, rep, company, "Dana"), await person(db_session, rep, company, "Mo")
    rows = [await enrolled(db_session, rep, old, who) for who in (cooling, opted)]
    (await db_session.get(ProspectRecord, cooling)).cooldown_until = date.today() + timedelta(days=20)
    (await db_session.get(ProspectRecord, opted)).do_not_contact = True
    await db_session.flush()

    result = await bulk.move(db_session, rep, old, PeopleMoveIn(enrollment_ids=[row.id for row in rows], to_sequence_id=new))

    assert result.done == 1 and [left.name for left in result.left] == ["Mo Lee"] and result.left[0].reason
    assert (await _fresh(db_session, rows[0].id)).status == "removed" and await _in(db_session, cooling, new) is not None
    stayed = await _fresh(db_session, rows[1].id)
    assert stayed.status == rows[1].status and stayed.stop_reason is None and await _in(db_session, opted, new) is None


async def test_in_a_full_day_moved_people_wait_for_room(db_session, monkeypatch):
    rep, company, old, new = await _two_campaigns(db_session)
    dana = await person(db_session, rep, company, "Dana")
    was = await enrolled(db_session, rep, old, dana)

    async def no_room(*_args, **_kwargs):
        return 0

    monkeypatch.setattr(capacity, "room_today", no_room)
    result = await bulk.move(db_session, rep, old, PeopleMoveIn(enrollment_ids=[was.id], to_sequence_id=new))

    assert (result.done, result.queued) == (1, 1)
    assert (await _in(db_session, dana, new)).status == "queued"


async def test_someone_else_s_people_are_left_and_nobody_moves_while_viewing_as_another(db_session):
    rep, company, old, new = await _two_campaigns(db_session)
    dana = await person(db_session, rep, company, "Dana")
    was = await enrolled(db_session, rep, old, dana)
    stranger = Actor(user_id=await make_user(db_session, role="ae", name="Olu Ae", email="olu.bulk@beacon.li"), email="olu.bulk@beacon.li", name="Olu Ae", role="ae")

    result = await bulk.take_out(db_session, stranger, old, PeopleBulkIn(enrollment_ids=[was.id]))
    assert result.done == 0 and result.left[0].reason == removal.words("Ada Rep", None)
    assert (await _fresh(db_session, was.id)).status == was.status

    viewing = Actor(user_id=rep.user_id, email=rep.email, name=rep.name, role=rep.role, impersonated_by=stranger.user_id)
    with pytest.raises(Unprocessable):
        await bulk.move(db_session, viewing, old, PeopleMoveIn(enrollment_ids=[was.id], to_sequence_id=new))


async def test_the_other_sequence_must_be_another_live_one(db_session):
    rep, company, old, _new = await _two_campaigns(db_session)
    was = await enrolled(db_session, rep, old, await person(db_session, rep, company, "Dana"))
    with pytest.raises(Unprocessable):
        await bulk.move_check(db_session, rep, old, PeopleMoveIn(enrollment_ids=[was.id], to_sequence_id=old))


async def test_people_enrolled_together_who_move_together_stay_together(db_session):
    rep, company, old, new = await _two_campaigns(db_session)
    people = [await person(db_session, rep, company, name) for name in ("Dana", "Mo", "Kim")]
    rows = [await enrolled(db_session, rep, old, who) for who in people]
    for row in rows:
        row.group_id = rows[0].id
    await db_session.flush()

    await bulk.move(db_session, rep, old, PeopleMoveIn(enrollment_ids=[rows[0].id, rows[1].id], to_sequence_id=new))

    first, second = await _in(db_session, people[0], new), await _in(db_session, people[1], new)
    assert first.group_id is not None and first.group_id == second.group_id and first.group_id != rows[0].id
    assert (await _fresh(db_session, rows[2].id)).status == rows[2].status


@pytest.mark.parametrize("field,value", [("do_not_contact", True), ("sequence_status", "unsubscribed"), ("instantly_status", "unsubscribed"), ("call_disposition", "do_not_contact_dnc")])
async def test_what_the_person_asked_for_still_blocks_a_move(db_session, field, value):
    rep, company, old, new = await _two_campaigns(db_session)
    dana = await person(db_session, rep, company, "Dana")
    was = await enrolled(db_session, rep, old, dana)
    setattr(await db_session.get(ProspectRecord, dana), field, value)
    await db_session.flush()

    check = await bulk.move_check(db_session, rep, old, PeopleMoveIn(enrollment_ids=[was.id], to_sequence_id=new))
    result = await bulk.move(db_session, rep, old, PeopleMoveIn(enrollment_ids=[was.id], to_sequence_id=new))

    assert check.done == 0 and result.done == 0 and result.left[0].reason
    assert (await _fresh(db_session, was.id)).status == was.status and await _in(db_session, dana, new) is None


async def test_a_bounced_address_moves_only_where_a_new_enrolment_could_go(db_session):
    """A bounce follows the enrol rule unchanged: a reviewed campaign takes them and skips its email steps; the move adds no pass for it."""
    rep, company, old, new = await _two_campaigns(db_session)
    dana, mo = await person(db_session, rep, company, "Dana"), await person(db_session, rep, company, "Mo")
    was = await enrolled(db_session, rep, old, dana)
    (await db_session.get(ProspectRecord, dana)).sequence_status = "bounced"
    (await db_session.get(ProspectRecord, mo)).sequence_status = "bounced"
    await db_session.flush()
    from gtm.modules.sequences import enroll

    fresh = (await enroll.check(db_session, rep, new, [mo]))[0]
    moved = await bulk.move_check(db_session, rep, old, PeopleMoveIn(enrollment_ids=[was.id], to_sequence_id=new))
    assert (moved.done == 1) == fresh.ok


# ---- Override on a move (R3.1, Rakesh 20 Nov 2026): the same judgement calls, by the same people, with a reason on record, as when adding someone.
WHY_MOVE = "Spoke to them, they asked for the other track."


async def test_a_move_check_says_who_can_be_moved_past_a_blocker_and_the_move_with_a_reason_does_it_and_logs_it(db_session):
    from gtm.modules.sequences.schemas import EnrollOverride
    from gtm.modules.sequences import stops

    rep, company, old, new = await _two_campaigns(db_session)
    dana, mo = await person(db_session, rep, company, "Dana"), await person(db_session, rep, company, "Mo")
    rows = [await enrolled(db_session, rep, old, who) for who in (dana, mo)]
    for who in (dana, mo):
        (await db_session.get(ProspectRecord, who)).sequence_status = "replied"
    await db_session.flush()
    ids = [row.id for row in rows]

    check = await bulk.move_check(db_session, rep, old, PeopleMoveIn(enrollment_ids=ids, to_sequence_id=new))
    assert check.done == 0 and [(left.name, left.blockers, left.can_override) for left in check.left] == [("Dana Lee", ["replied"], True), ("Mo Lee", ["replied"], True)]
    # The check with the override shows what the move will do; without a reason for Mo, Mo stays.
    body = PeopleMoveIn(enrollment_ids=ids, to_sequence_id=new, overrides=[EnrollOverride(prospect_id=dana, reason=WHY_MOVE)])
    assert (await bulk.move_check(db_session, rep, old, body)).done == 1

    result = await bulk.move(db_session, rep, old, body)

    assert result.done == 1 and [(left.name, left.can_override) for left in result.left] == [("Mo Lee", True)]
    moved = await _in(db_session, dana, new)
    assert moved is not None and moved.moved_from_enrollment_id == rows[0].id and (await _fresh(db_session, rows[0].id)).status == "removed"
    assert (await _fresh(db_session, rows[1].id)).status == rows[1].status and await _in(db_session, mo, new) is None
    logged = await db_session.scalar(select(AccessEventRecord).where(AccessEventRecord.action == rules.OVERRIDE))
    assert logged.target_id == str(moved.id) and logged.detail["reason"] == WHY_MOVE and logged.detail["blockers"] == ["replied"] and logged.actor_id == rep.user_id
    # The override lasts: the new campaign isn't ended by the same "replied" the moment its first step is due.
    assert (await stops.let_past(db_session, [moved.id])) == {moved.id: {"replied"}}
    assert await rules.stop_now(db_session, moved, {}) is None


async def test_someone_who_may_not_override_cannot_move_a_person_past_it_and_nothing_goes_past_a_hard_block(db_session):
    from gtm.modules.sequences.schemas import EnrollOverride

    rep, company, old, new = await _two_campaigns(db_session)
    dana, mo = await person(db_session, rep, company, "Dana"), await person(db_session, rep, company, "Mo")
    rows = [await enrolled(db_session, rep, old, who) for who in (dana, mo)]
    (await db_session.get(ProspectRecord, dana)).sequence_status = "replied"
    (await db_session.get(ProspectRecord, mo)).title = "Finance Director"  # became one after they were added
    await db_session.flush()
    # A teammate who sends neither campaign, isn't on the account and didn't add them: _picked leaves them out before any override is read.
    other = await rep_actor(db_session, "sdr")
    overrides = [EnrollOverride(prospect_id=who, reason=WHY_MOVE) for who in (dana, mo)]
    outsider = await bulk.move(db_session, other, old, PeopleMoveIn(enrollment_ids=[row.id for row in rows], to_sequence_id=new, overrides=overrides))
    assert outsider.done == 0 and {left.reason for left in outsider.left} == {removal.words("Ada Rep", None)}

    # The rep who may override: the reply is gone past, the finance title never is.
    result = await bulk.move(db_session, rep, old, PeopleMoveIn(enrollment_ids=[row.id for row in rows], to_sequence_id=new, overrides=overrides))
    assert result.done == 1 and [(left.name, left.reason, left.blockers, left.can_override) for left in result.left] == [("Mo Lee", rules.FINANCE, [], False)]
    assert (await _fresh(db_session, rows[1].id)).status == rows[1].status
    assert len((await db_session.scalars(select(AccessEventRecord).where(AccessEventRecord.action == rules.OVERRIDE))).all()) == 1


# ---- Who takes someone out (R3.2, Rakesh 20 Nov 2026): whoever added them, the rep it sends as, or an admin. A teammate on the account adds them to their own.
async def test_only_whoever_added_them_the_rep_it_sends_as_or_an_admin_takes_someone_out(db_session):
    from gtm.modules.sequences import actions, enroll
    from gtm.modules.sequences.schemas import EnrollIn
    from gtm.platform.errors import Forbidden
    from tests.gtm.factories import make_account
    from tests.gtm.test_gtm_outreach import admin_actor

    ae, sdr = await rep_actor(db_session, "ae"), await rep_actor(db_session, "sdr")
    account = await make_account(db_session, name="Shared Co", domain="sharedco.example", assigned_to_id=ae.user_id, sdr_id=sdr.user_id)
    old = await sequence_with(db_session, sdr, [email_step(), email_step(2)], name="SDR track")
    new = await sequence_with(db_session, ae, [email_step()], name="AE track")
    dana, mo, kim = [await person(db_session, ae, account, name, sdr_id=sdr.user_id) for name in ("Dana", "Mo", "Kim")]
    rows = [await enrolled(db_session, sdr, old, who) for who in (dana, mo, kim)]
    said = removal.words("Ada Rep", None)

    # The account's AE works these people too, but didn't add them: one by one, several at once, or by a move, they stay.
    with pytest.raises(Forbidden) as refused:
        await actions.remove(db_session, ae, rows[0].id)
    assert refused.value.args[0] == said and said.endswith(removal.OWN)
    assert [left.reason for left in (await bulk.take_out(db_session, ae, old, PeopleBulkIn(enrollment_ids=[rows[0].id]))).left] == [said]
    assert (await bulk.move(db_session, ae, old, PeopleMoveIn(enrollment_ids=[rows[0].id], to_sequence_id=new))).done == 0
    assert (await _fresh(db_session, rows[0].id)).status == rows[0].status
    # What they do instead: their own campaign with the same person, beside the SDR's (one each, migration 339).
    assert (await enroll.enroll(db_session, ae, new, EnrollIn(prospect_ids=[dana]))).enrolled == 1
    assert (await _fresh(db_session, rows[0].id)).status == rows[0].status

    # Whoever added them does, and so does an admin.
    assert (await actions.remove(db_session, sdr, rows[0].id)).status == "removed"
    assert (await bulk.take_out(db_session, await admin_actor(db_session), old, PeopleBulkIn(enrollment_ids=[rows[1].id]))).done == 1
    # A campaign an admin started for the rep is the rep's to stop: they send it.
    kims = await _fresh(db_session, rows[2].id)
    kims.enrolled_by = (await admin_actor(db_session)).user_id
    await db_session.flush()
    assert (await bulk.take_out(db_session, sdr, old, PeopleBulkIn(enrollment_ids=[rows[2].id]))).done == 1
