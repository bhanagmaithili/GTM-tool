"""WhatsApp, iMessage and video pitch steps in a campaign you review (Rakesh, 14 Nov 2026): a card on Review & send with the message to copy
and Mark sent. Nothing is sent or checked by the CRM; the rep's word logs one touch and moves the campaign on."""
from __future__ import annotations

import pytest
from sqlalchemy import select, text

from gtm.modules.outreach import actions, page
from gtm.modules.outreach.models import OutreachDraftRecord
from gtm.modules.outreach.schemas import DraftEdit
from gtm.modules.sequences.models import RunRecord
from gtm.modules.sequences.schemas import StepIn
from gtm.modules.sequences.service import problems
from gtm.platform.errors import Unprocessable
from tests.gtm.test_gtm_outreach import company_for, draft_of, email_step, enrolled, now, person, rep_actor, sequence_with, soon

_d = OutreachDraftRecord


def touch(kind: str, **fields) -> StepIn:
    return StepIn(kind=kind, wait_amount=0, title=f"{kind} {{{{first_name}}}}", notes="Hi {{first_name}}, a quick note about {{company}}.", **fields)


async def scene(session, steps: list[StepIn], **who):
    rep = await rep_actor(session)
    company = await company_for(session, rep)
    contact = await person(session, rep, company, "Dana", **({"phone": "+14155550100"} | who))
    sequence = await sequence_with(session, rep, steps)
    enrollment = await enrolled(session, rep, sequence, contact)
    return rep, contact, enrollment


async def runs_of(session, enrollment) -> list[tuple]:
    rows = (await session.scalars(select(RunRecord).where(RunRecord.enrollment_id == enrollment.id).order_by(RunRecord.step_number))).all()
    return [(run.kind, run.status, run.outcome, run.task_id is not None) for run in rows]


async def activities(session, contact) -> list[tuple]:
    return [tuple(row) for row in (await session.execute(text("SELECT type, medium, source, content, metadata->>'marked_by_hand' FROM activities WHERE contact_id = :c ORDER BY created_at"), {"c": contact})).all()]


@pytest.mark.parametrize("kind,label", [("whatsapp", "WhatsApp"), ("imessage", "iMessage"), ("video_pitch", "Video pitch")])
async def test_a_hand_touch_is_a_card_with_the_message_and_no_my_day_task(db_session, kind, label):
    rep, contact, enrollment = await scene(db_session, [touch(kind), email_step(2)])
    assert await runs_of(db_session, enrollment) == [(kind, "waiting", None, False)]
    draft = await draft_of(db_session, contact)
    assert (draft.channel, draft.status, draft.body, draft.error) == (kind, "draft", "Hi Dana, a quick note about Acme.", None)
    card = await page.card_of(db_session, draft.id)
    assert (card.channel, card.channel_label, card.contact.phone, card.message_check) == (kind, label, "+14155550100", None)
    # Once its day comes it is in the rep's list for the day, like any other step.
    seen = await page.build(db_session, rep, None, None, soon())
    groups = {name: [one.id for one in getattr(seen, name)] for name in ("due_today", "overdue", "upcoming", "needs_you", "approved")}
    assert [name for name, ids in groups.items() if draft.id in ids] in (["due_today"], ["overdue"]), groups
    assert await page.count_for(db_session, rep, None, soon()) >= 1
    # It is never approved: the rep sends it themselves.
    with pytest.raises(Unprocessable, match="You send this one yourself"):
        await actions.approve(db_session, rep, draft.id, now())


@pytest.mark.parametrize("kind", ["whatsapp", "imessage", "video_pitch"])
async def test_mark_sent_logs_one_touch_of_its_own_type_and_the_campaign_moves_on(db_session, kind):
    rep, contact, enrollment = await scene(db_session, [touch(kind), email_step(2)])
    draft = await draft_of(db_session, contact)
    await actions.mark_sent(db_session, rep, draft.id, now())
    await db_session.refresh(draft)
    assert (draft.status, draft.approved_by) == ("sent", rep.user_id) and draft.sent_at is not None
    logged = await activities(db_session, contact)
    assert len(logged) == 1 and logged[0][:3] == (kind, kind, "campaign") and logged[0][3].endswith("Hi Dana, a quick note about Acme.") and logged[0][4] == "true"
    # The next step is scheduled only now, as after a call: these steps are part of the sequence's timing.
    assert await runs_of(db_session, enrollment) == [(kind, "done", "sent", False), ("email", "waiting", None, False)]
    await db_session.refresh(enrollment)
    assert enrollment.current_step == 2
    with pytest.raises(Unprocessable):
        await actions.mark_sent(db_session, rep, draft.id, now())
    assert len(await activities(db_session, contact)) == 1


async def test_what_the_rep_changed_before_sending_is_what_is_logged(db_session):
    rep, contact, _enrollment = await scene(db_session, [touch("whatsapp")])
    draft = await draft_of(db_session, contact)
    card = await actions.edit(db_session, rep, draft.id, DraftEdit(subject=None, body="Hi Dana, free Thursday?"), now())
    assert (card.body, card.edited, card.status) == ("Hi Dana, free Thursday?", True, "draft")
    await actions.mark_sent(db_session, rep, draft.id, now())
    assert (await activities(db_session, contact))[0][3] == "WhatsApp: Hi Dana, free Thursday?"


async def test_the_next_step_waits_until_the_touch_is_marked_or_skipped(db_session):
    rep, contact, enrollment = await scene(db_session, [touch("whatsapp"), email_step(2)])
    assert len(await runs_of(db_session, enrollment)) == 1
    draft = await draft_of(db_session, contact)
    await actions.skip(db_session, rep, draft.id, now())
    assert [(kind, status) for kind, status, _outcome, _task in await runs_of(db_session, enrollment)] == [("whatsapp", "skipped"), ("email", "waiting")]
    assert await activities(db_session, contact) == []


@pytest.mark.parametrize("kind,skipped", [("whatsapp", True), ("imessage", True), ("video_pitch", False)])
async def test_someone_with_no_phone_number_skips_whatsapp_and_imessage(db_session, kind, skipped):
    _rep, contact, enrollment = await scene(db_session, [touch(kind), email_step(2)], phone=None)
    first = (await runs_of(db_session, enrollment))[0]
    assert first == ((kind, "skipped", "no_phone", False) if skipped else (kind, "waiting", None, False))
    assert (await draft_of(db_session, contact)).channel == ("email" if skipped else kind)


async def test_an_older_sequence_that_sends_without_review_keeps_the_my_day_task(db_session):
    rep = await rep_actor(db_session)
    company = await company_for(db_session, rep)
    contact = await person(db_session, rep, company, "Dana", phone="+14155550100")
    sequence = await sequence_with(db_session, rep, [touch("whatsapp")])
    await db_session.execute(text("UPDATE sequences SET reviewed = false WHERE id = :id"), {"id": sequence})
    db_session.expire_all()
    enrollment = await enrolled(db_session, rep, sequence, contact)
    assert await runs_of(db_session, enrollment) == [("whatsapp", "waiting", None, True)]
    assert await db_session.scalar(select(_d.id).where(_d.contact_id == contact)) is None


def test_a_hand_touch_takes_no_ai_piece_and_the_new_kinds_are_steps():
    assert problems([touch("imessage"), touch("video_pitch")]) == [[], []]
    found = problems([StepIn(kind="whatsapp", notes="Hi {{first_name}}, {{ai: one sentence about their work}}")])[0]
    assert found == ["An AI piece can't go in a WhatsApp step: you send it yourself, so write the whole message."]
