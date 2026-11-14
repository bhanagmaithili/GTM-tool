"""The sequence editor's preview for a real prospect (Rakesh, 13 Nov): "Selecting a prospect should show what is actually written for that
prospect." The writer is asked for the steps it writes, with exactly what a real draft's run gives it, and nobody is enrolled."""
from __future__ import annotations

import json
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import func, select, text

from gtm.modules.outreach import draft_preview, drafter
from gtm.modules.outreach.models import DraftPreviewRecord, OutreachDraftRecord
from gtm.modules.sequences import preview as sequence_preview
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.modules.sequences.schemas import PreviewIn, PreviewWriteIn, StepIn
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Unprocessable
from tests.gtm.test_gtm_outreach import company_for, email_step, person, rep_actor, sequence_with, set_slot, soon
from tests.gtm.test_gtm_writing_rules import run_of, waiting_draft

_p = DraftPreviewRecord
OWN_WORDS = StepIn(kind="email", wait_amount=3, ai_draft=False, thread_reply=True, body="Hi {{first_name}}, still worth a call?")


async def scene(session, *, slot: bool = True):
    rep = await rep_actor(session)
    company = await company_for(session, rep)
    contact = await person(session, rep, company, "Dana")
    sequence = await sequence_with(session, rep, [email_step(), StepIn(kind="email", wait_amount=2, thread_reply=True, goal="Follow up on the first"), OWN_WORDS])
    if slot:
        await set_slot(session)
    return rep, contact, sequence


async def runs(session) -> list[StudioRunRecord]:
    return list((await session.scalars(select(StudioRunRecord).where(StudioRunRecord.request["mode"].astext == "preview").order_by(StudioRunRecord.request["step_index"].astext))).all())


async def test_a_real_prospect_shows_which_steps_the_writer_writes_and_what_is_thin(db_session):
    rep, contact, sequence = await scene(db_session)
    example = await sequence_preview.preview(db_session, rep, sequence, PreviewIn())
    assert example.real is False and example.thin == [] and all(item.written is None for item in example.items)

    seen = await sequence_preview.preview(db_session, rep, sequence, PreviewIn(prospect_id=contact))
    first, second, own = seen.items
    assert seen.real and seen.person == "Dana Lee" and seen.writes_left == draft_preview.WRITES_PER_HOUR and seen.write_blocked is None
    assert (first.drafted, first.goal, first.body, first.written) == (True, "Say hello", None, None) and second.drafted and second.goal == "Follow up on the first"
    assert own.drafted is False and own.body == "Hi Dana, still worth a call?" and own.goal is None
    assert any("no research on" in note for note in seen.thin) and any("No signals" in note for note in seen.thin)


async def test_asking_writes_each_step_as_a_real_draft_would_be_and_enrolls_nobody(db_session):
    rep, contact, sequence = await scene(db_session)
    seen = await sequence_preview.write(db_session, rep, sequence, PreviewWriteIn(prospect_id=contact))
    assert [item.written.status if item.written else None for item in seen.items] == ["writing", "writing", None] and seen.writes_left == draft_preview.WRITES_PER_HOUR - 2
    first_run, second_run = await runs(db_session)
    assert first_run.job_slot == "outreach_drafter" and first_run.status == "queued" and first_run.started_by_id == rep.user_id

    # The request is a real draft's: the same fields, the same prompt, and it reads as a step's first draft.
    real = await waiting_draft(db_session, rep)
    real_item = json.loads((await drafter.build(db_session, await run_of(db_session, real), soon()))["data"])["items"][0]
    payload = await drafter.build(db_session, first_run, soon())
    item = json.loads(payload["data"])["items"][0]
    row = await db_session.scalar(select(_p).where(_p.run_id == first_run.id))
    assert payload["mode"] == "batch" and payload["batch_size"] == 1 and set(item) == set(real_item)
    assert item["draft_id"] == str(row.id) and item["contact_id"] == str(contact) and item["channel"] == "email" and item["thread"] == "new" and item["prompt_key"] == "email_new"
    assert item["goal"] == "Say hello" and item["team_prompt"] == real_item["team_prompt"] and item["context"]["contact"]
    follow_up = json.loads((await drafter.build(db_session, second_run, soon()))["data"])["items"][0]
    assert follow_up["thread"] == "reply" and follow_up["prompt_key"] == "email_reply" and follow_up["goal"] == "Follow up on the first"

    await drafter.finish(db_session, first_run, status="succeeded", output={"drafts": [{"draft_id": str(row.id), "subject": "Quick question, Dana", "body": "Hi Dana,\n\nSaw the news about Acme.\n\nBest,\nAda"}]}, error=None, now=soon())
    await drafter.finish(db_session, second_run, status="succeeded", output={"drafts": [{"draft_id": str((await db_session.scalar(select(_p).where(_p.run_id == second_run.id))).id), "body": None, "reason": "No first email to follow."}]}, error=None, now=soon())
    await db_session.commit()
    seen = await sequence_preview.preview(db_session, rep, sequence, PreviewIn(prospect_id=contact))
    wrote, declined, _ = (item.written for item in seen.items)
    assert (wrote.status, wrote.subject) == ("written", "Quick question, Dana") and "Saw the news about Acme." in wrote.body
    assert (declined.status, declined.note, declined.body) == ("failed", "Not written: No first email to follow.", None)

    # Nobody was enrolled, no draft was made for them, and their timeline knows nothing of it.
    assert await db_session.scalar(select(func.count()).select_from(EnrollmentRecord).where(EnrollmentRecord.contact_id == contact)) == 0
    assert await db_session.scalar(select(func.count()).select_from(OutreachDraftRecord).where(OutreachDraftRecord.contact_id == contact)) == 0
    assert (await db_session.execute(text("select count(*) from activities where contact_id = :c"), {"c": contact})).scalar_one() == 0


async def test_one_step_can_be_asked_for_and_a_step_with_its_own_words_cannot(db_session):
    rep, contact, sequence = await scene(db_session)
    seen = await sequence_preview.write(db_session, rep, sequence, PreviewWriteIn(prospect_id=contact, numbers=[2]))
    assert [bool(item.written) for item in seen.items] == [False, True, False] and len(await runs(db_session)) == 1
    with pytest.raises(Unprocessable, match="its own words"):
        await sequence_preview.write(db_session, rep, sequence, PreviewWriteIn(prospect_id=contact, numbers=[3]))
    # Asking again while it's being written doesn't ask twice.
    await sequence_preview.write(db_session, rep, sequence, PreviewWriteIn(prospect_id=contact, numbers=[2]))
    assert len(await runs(db_session)) == 1


async def test_a_rep_has_thirty_asks_an_hour(db_session):
    rep, contact, sequence = await scene(db_session)
    slot = await db_session.get(StudioJobSlotRecord, "outreach_drafter")
    for index in range(draft_preview.WRITES_PER_HOUR - 1):
        db_session.add(StudioRunRecord(id=uuid.uuid4(), job_slot=slot.key, workflow_id=slot.studio_id, status="succeeded", is_test=False, started_by_id=rep.user_id, queued_at=soon() - timedelta(minutes=index), counts={}, skipped=[], request={"mode": "preview"}))
    await db_session.flush()
    with pytest.raises(Unprocessable, match="you have 1 left"):
        await sequence_preview.write(db_session, rep, sequence, PreviewWriteIn(prospect_id=contact))
    seen = await sequence_preview.write(db_session, rep, sequence, PreviewWriteIn(prospect_id=contact, numbers=[1]))
    assert seen.writes_left == 0
    # Someone else's asks are their own.
    other = await rep_actor(db_session)
    assert await draft_preview.writes_left(db_session, other.user_id, soon()) == draft_preview.WRITES_PER_HOUR


async def test_a_write_that_never_comes_back_stops_saying_writing_and_can_be_asked_again(db_session):
    rep, contact, sequence = await scene(db_session)
    await sequence_preview.write(db_session, rep, sequence, PreviewWriteIn(prospect_id=contact, numbers=[1]))
    row = await db_session.scalar(select(_p))
    row.asked_at = row.asked_at - draft_preview.GIVE_UP_AFTER - timedelta(minutes=1)
    await db_session.commit()
    seen = await sequence_preview.preview(db_session, rep, sequence, PreviewIn(prospect_id=contact))
    assert (seen.items[0].written.status, seen.items[0].written.note) == ("failed", draft_preview.NO_ANSWER)
    await sequence_preview.write(db_session, rep, sequence, PreviewWriteIn(prospect_id=contact, numbers=[1]))
    assert len(await runs(db_session)) == 2 and (await db_session.scalar(select(func.count()).select_from(_p))) == 1  # the same preview, asked again


async def test_the_writer_cant_be_asked_while_it_is_off_or_while_viewing_as_someone(db_session):
    rep, contact, sequence = await scene(db_session, slot=False)
    seen = await sequence_preview.preview(db_session, rep, sequence, PreviewIn(prospect_id=contact))
    assert "switched off" in seen.write_blocked
    with pytest.raises(Conflict, match="switched off"):
        await sequence_preview.write(db_session, rep, sequence, PreviewWriteIn(prospect_id=contact))
    await set_slot(db_session)
    viewing = Actor(user_id=rep.user_id, email=rep.email, name=rep.name, role=rep.role, impersonated_by=uuid.uuid4())
    with pytest.raises(Conflict, match="viewing as someone else"):
        await sequence_preview.write(db_session, viewing, sequence, PreviewWriteIn(prospect_id=contact))
    assert await runs(db_session) == []


async def test_previews_are_kept_through_a_save_of_the_draft_and_listed_as_recent(db_session):
    """Rakesh, 14 Nov: coming back later shows them. Saving a draft gives its steps new ids, which is what blanked the panel."""
    from gtm.modules.sequences import service
    from gtm.modules.sequences.schemas import StepIn as Step

    rep, contact, sequence = await scene(db_session)
    await sequence_preview.write(db_session, rep, sequence, PreviewWriteIn(prospect_id=contact, numbers=[1], draft=False))
    row = await db_session.scalar(select(_p))
    row.status, row.subject, row.body = "written", "Quick question", "Hi Dana, saw the news."
    assert row.step_number == 1
    await db_session.commit()

    # The rep edits the sequence: a draft copy, saved, so every step has a new id.
    await service.start_draft(db_session, rep, sequence)
    await service.save_draft(db_session, rep, sequence, [Step(kind="email", wait_amount=0, goal="Say hello, shorter", thread_reply=False), Step(kind="email", wait_amount=2, thread_reply=True, goal="Follow up on the first"), OWN_WORDS])

    seen = await sequence_preview.preview(db_session, rep, sequence, PreviewIn(prospect_id=contact, draft=True))
    first = seen.items[0].written
    assert (first.status, first.body, first.earlier) == ("written", "Hi Dana, saw the news.", True)
    assert seen.items[1].written is None
    # The live version still has its own step ids: not marked as earlier there.
    assert (await sequence_preview.preview(db_session, rep, sequence, PreviewIn(prospect_id=contact, draft=False))).items[0].written.earlier is False
    # With nobody picked, the panel is told who to come back to.
    blank = await sequence_preview.preview(db_session, rep, sequence, PreviewIn(prospect_id=None, draft=True))
    assert [(one.prospect_id, one.name) for one in blank.recent] == [(contact, "Dana Lee")]


async def test_a_preview_older_than_14_days_or_someone_else_s_is_not_shown(db_session):
    rep, contact, sequence = await scene(db_session)
    await sequence_preview.write(db_session, rep, sequence, PreviewWriteIn(prospect_id=contact, numbers=[1], draft=False))
    row = await db_session.scalar(select(_p))
    row.status, row.body = "written", "Hi Dana."
    other = await rep_actor(db_session)
    assert (await sequence_preview.preview(db_session, other, sequence, PreviewIn(prospect_id=contact, draft=False))).items[0].written is None
    assert (await sequence_preview.preview(db_session, other, sequence, PreviewIn(prospect_id=None, draft=False))).recent == []
    row.asked_at = row.asked_at - timedelta(days=15)
    await db_session.flush()
    old = await sequence_preview.preview(db_session, rep, sequence, PreviewIn(prospect_id=contact, draft=False))
    assert old.items[0].written is None and old.recent == []
