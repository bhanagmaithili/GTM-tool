"""AI pieces in a step's own words (Rakesh, 14 Nov 2026): ``{{ai: ...}}`` is written for each person, the words around it go as the rep wrote
them, and a piece that can't be written holds the draft for the rep. Nothing with a gap is approved or sent."""
from __future__ import annotations

import json
from datetime import timedelta

import pytest
from sqlalchemy import select

from gtm.modules.outreach import actions, draft_preview, page, pieces
from gtm.modules.outreach.models import DraftPreviewRecord
from gtm.modules.sequences import merge, template_writer
from gtm.modules.sequences import preview as sequence_preview
from gtm.modules.sequences.schemas import PreviewIn, PreviewWriteIn, StepIn
from gtm.modules.sequences.service import problems
from gtm.modules.sourcing import run_failures, runs
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.platform.errors import Unprocessable
from tests.gtm.test_gtm_outreach import company_for, draft_of, enrolled, person, rep_actor, sequence_with, soon

WORDS = "Hi {{first_name}},\n\n{{ai: one sentence about their company's recent work}} We help teams like {{company}} go live faster.\n\nWorth a call?"
OWN = StepIn(kind="email", ai_draft=False, subject="{{company}} and go-lives", body=WORDS)


async def switch_on(session, key: str = "template_pieces") -> None:
    slot = await session.get(StudioJobSlotRecord, key)
    slot.enabled = True
    await session.flush()


async def scene(session, *, on: bool = True, step: StepIn = OWN):
    rep = await rep_actor(session)
    if on:
        await switch_on(session)
    company = await company_for(session, rep)
    contact = await person(session, rep, company, "Dana", title="Head of Services")
    sequence = await sequence_with(session, rep, [step])
    await enrolled(session, rep, sequence, contact)
    return rep, contact, sequence, await draft_of(session, contact)


async def the_run(session, draft) -> StudioRunRecord:
    return await session.get(StudioRunRecord, draft.drafting_run_id)


def test_pieces_are_found_numbered_marked_and_placed_and_fields_are_untouched():
    text = "Hi {{first_name}}, {{ai: a line on their role}} and {{ AI : a line on their news }}."
    assert merge.pieces_in(text) == [("p1", "a line on their role"), ("p2", "a line on their news")]
    assert merge.unknown_fields(text) == [] and merge.render(text, {"first_name": "Dana"}) == (text.replace("{{first_name}}", "Dana"), [])
    assert merge.marked(text) == "Hi {{first_name}}, {{piece:p1}} and {{piece:p2}}."
    assert merge.place(text, {"p1": "You run services.", "p2": " "}) == ("Hi {{first_name}}, You run services. and {{ AI : a line on their news }}.", ["p2"])


def test_a_step_takes_three_pieces_at_most_with_a_real_instruction_and_none_in_the_subject():
    four = " ".join("{{ai: one sentence about them}}" for _ in range(4))
    assert problems([StepIn(kind="email", ai_draft=False, subject="Hi", body=OWN.body)]) == [[]]
    assert any("3 AI pieces at most; this has 4" in line for line in problems([StepIn(kind="email", ai_draft=False, subject="Hi", body=four)])[0])
    assert any("5 to 200 characters" in line for line in problems([StepIn(kind="email", ai_draft=False, subject="Hi", body="Hi {{ai: x}}")])[0])
    assert any("not in the subject" in line for line in problems([StepIn(kind="email", ai_draft=False, subject="{{ai: a subject for them}}", body="Hi")])[0])
    assert any("3 AI pieces at most" in line for line in problems([StepIn(kind="linkedin", linkedin_category="dm", ai_draft=False, notes=four)])[0])


async def test_the_slots_ship_off_with_the_piece_writers_id(db_session):
    for key in pieces.SLOTS.values():
        slot = await db_session.get(StudioJobSlotRecord, key)
        assert (slot.kind, slot.enabled, slot.studio_id) == ("agent", False, "6af7b6c89972241492f08831")


async def test_a_draft_with_pieces_waits_and_the_agent_gets_only_what_a_piece_needs(db_session):
    rep, contact, _sequence, draft = await scene(db_session)
    assert draft.body is None and draft.error is None and draft.subject == "Acme and go-lives"
    assert draft.inputs["pieces"]["words"].startswith("Hi Dana,\n\n{{ai: one sentence about their company's recent work}} We help teams like Acme")

    assert await pieces.plan(db_session, soon(), allowed=False) == 0
    assert await pieces.plan(db_session, soon(), allowed=True) == 1 and await pieces.plan(db_session, soon(), allowed=True) == 0
    await db_session.flush()
    await db_session.refresh(draft)
    run = await the_run(db_session, draft)
    assert run.job_slot == "template_pieces" and run.workflow_id == "6af7b6c89972241492f08831" and run.request["mode"] == "pieces"

    payload = await runs._payload_for(db_session, run, soon())
    assert set(payload) == {"mode", "draft_id", "channel", "fixed_words", "pieces", "person", "account_summary", "signals", "workspace", "rep", "writing_rules"}
    assert payload["draft_id"] == str(draft.id) and payload["channel"] == "email" and payload["workspace"] == "sales" and payload["rep"] == {"name": rep.name}
    assert payload["fixed_words"].startswith("Hi Dana,\n\n{{piece:p1}} We help teams like Acme") and payload["pieces"] == [{"id": "p1", "instruction": "one sentence about their company's recent work"}]
    assert payload["person"] == {"name": "Dana Lee", "title": "Head of Services", "company": "Acme"}
    # Not the whole context object, and nothing Beacon-side for it to quote.
    assert not any(word in json.dumps(payload) for word in ("other_contacts", "touches", "beacon_facts", "proof_points", "replies"))


async def test_the_crm_places_the_text_and_the_reps_words_do_not_change(db_session):
    rep, contact, _sequence, draft = await scene(db_session)
    await pieces.plan(db_session, soon(), allowed=True)
    await db_session.flush()
    await db_session.refresh(draft)
    run = await the_run(db_session, draft)
    # The agent may send back more than it was asked: only the piece's text is used.
    await runs.finish(db_session, run, status="succeeded", output={"draft_id": str(draft.id), "fixed_words": "Something else entirely", "pieces": [{"id": "p1", "text": "Acme opened a second delivery centre in March.", "reason": ""}]}, error=None, now=soon())
    await db_session.flush()
    await db_session.refresh(draft)
    assert draft.body == draft.generated_body == "Hi Dana,\n\nAcme opened a second delivery centre in March. We help teams like Acme go live faster.\n\nWorth a call?"
    assert draft.error is None and draft.drafting_run_id is None and draft.inputs["pieces"]["filled"] == {"p1": "Acme opened a second delivery centre in March."}
    assert (await page.card_of(db_session, draft.id)).message_check.stops == []


@pytest.mark.parametrize("output,error,why", [
    ({"pieces": [{"id": "p1", "text": "", "reason": "no recent news or signal about this company in the input"}]}, None, "Not written for this person: no recent news or signal about this company in the input."),
    ({"pieces": [{"id": "p1", "text": "See {{company}} news", "reason": ""}]}, None, "Not written for this person: the writer didn't answer."),
    ({}, None, "Not written for this person: the writer didn't answer."),
    (None, "Studio is down.", "Not written for this person: Studio is down."),
])  # fmt: skip
async def test_an_empty_piece_or_a_failed_run_holds_the_draft_with_the_gap_showing(db_session, output, error, why):
    rep, contact, _sequence, draft = await scene(db_session)
    await pieces.plan(db_session, soon(), allowed=True)
    await db_session.flush()
    await db_session.refresh(draft)
    await runs.finish(db_session, await the_run(db_session, draft), status="failed" if error else "succeeded", output=output, error=error, now=soon())
    await db_session.flush()
    await db_session.refresh(draft)
    assert draft.error.startswith(why) and "Write the sentence yourself" in draft.error and draft.drafting_run_id is None
    assert "{{ai: one sentence about their company's recent work}}" in draft.body and draft.body.startswith("Hi Dana,")
    # Held means held: the card's own check names the gap, approve refuses it in the same words, and it isn't asked for again.
    assert "placeholder" in (await page.card_of(db_session, draft.id)).message_check.stops[0]
    with pytest.raises(Unprocessable, match="placeholder"):
        await actions.approve(db_session, rep, draft.id, soon())

    assert await pieces.plan(db_session, soon(), allowed=True) == 0


@pytest.mark.parametrize("subject,body,said", [
    ("Acme and go-lives", "Hi Dana,\n\nSee you soon, [Name].\n\nWorth a call?", "It still has a placeholder in it: [Name]"),
    ("Acme and go-lives", "Hi Dana,\n\nSee you on {{meeting_date}}.\n\nWorth a call?", "It still has a placeholder in it: {{meeting_date}}"),
    ("{{title}} and go-lives", "Hi Dana,\n\nSee you soon, [Name].\n\nWorth a call?", "It still has a placeholder in it: [Name]"),
    ("{{title}} and go-lives", "Hi Dana,\n\nIs go-live speed on your list this year?\n\nWorth a call?", "The subject still has a placeholder in double braces"),
])  # fmt: skip
async def test_the_existing_placeholder_stop_keeps_its_words_and_the_new_one_only_adds_the_subject(db_session, subject, body, said):
    rep, _contact, _sequence, draft = await scene(db_session, step=StepIn(kind="email", ai_draft=False, subject="Acme and go-lives", body="Hi {{first_name}}, worth a call?"))
    draft.subject, draft.body, draft.edited = subject, body, True
    await db_session.flush()
    with pytest.raises(Unprocessable) as stopped:
        await actions.approve(db_session, rep, draft.id, soon())
    assert said in str(stopped.value)


async def test_a_run_that_never_started_holds_the_draft_too(db_session):
    _rep, _contact, _sequence, draft = await scene(db_session)
    await pieces.plan(db_session, soon(), allowed=True)
    await db_session.flush()
    await db_session.refresh(draft)
    run = await the_run(db_session, draft)
    run.error = "Studio refused the request."
    await run_failures.after_failure(db_session, run, soon())
    await db_session.flush()
    await db_session.refresh(draft)
    assert draft.drafting_run_id is None and draft.error.startswith("Not written for this person: Studio refused the request.") and "{{ai:" in draft.body


async def test_with_the_job_switched_off_every_draft_is_held_for_the_rep(db_session):
    _rep, _contact, _sequence, draft = await scene(db_session, on=False)
    assert await pieces.plan(db_session, soon(), allowed=True) == 0
    await db_session.flush()
    await db_session.refresh(draft)
    assert draft.error == pieces.OFF and "{{ai:" in draft.body and draft.drafting_run_id is None
    assert await db_session.scalar(select(StudioRunRecord.id).where(StudioRunRecord.job_slot.in_(list(pieces.SLOTS.values())))) is None


async def test_what_the_rep_wrote_while_it_was_out_stays_theirs(db_session):
    _rep, _contact, _sequence, draft = await scene(db_session)
    await pieces.plan(db_session, soon(), allowed=True)
    await db_session.flush()
    await db_session.refresh(draft)
    run = await the_run(db_session, draft)
    draft.body, draft.edited = "My own words.", True
    await runs.finish(db_session, run, status="succeeded", output={"pieces": [{"id": "p1", "text": "Something."}]}, error=None, now=soon())
    await db_session.flush()
    await db_session.refresh(draft)
    assert draft.body == "My own words." and draft.drafting_run_id is None


async def test_a_preview_write_fills_the_pieces_for_a_real_person_within_the_same_allowance(db_session):
    rep, contact, sequence, _draft = await scene(db_session)
    seen = await sequence_preview.preview(db_session, rep, sequence, PreviewIn(prospect_id=contact))
    assert (seen.items[0].drafted, seen.items[0].ai_pieces, seen.write_blocked) == (False, 1, None) and "{{ai:" in seen.items[0].body
    seen = await sequence_preview.write(db_session, rep, sequence, PreviewWriteIn(prospect_id=contact))
    assert seen.items[0].written.status == "writing" and seen.writes_left == draft_preview.WRITES_PER_HOUR - 1
    run = await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.request["mode"].astext == "preview"))
    assert run.job_slot == "template_pieces" and run.started_by_id == rep.user_id
    payload = await runs._payload_for(db_session, run, soon())
    row = await db_session.scalar(select(DraftPreviewRecord).where(DraftPreviewRecord.run_id == run.id))
    assert payload["mode"] == "pieces" and payload["draft_id"] == str(row.id) and payload["fixed_words"].startswith("Hi Dana,\n\n{{piece:p1}}")

    await runs.finish(db_session, run, status="succeeded", output={"drafts": [{"draft_id": str(row.id), "pieces": [{"id": "p1", "text": "Acme hired a new head of delivery."}]}]}, error=None, now=soon())
    seen = await sequence_preview.preview(db_session, rep, sequence, PreviewIn(prospect_id=contact))
    assert seen.items[0].written.status == "written" and seen.items[0].written.body.startswith("Hi Dana,\n\nAcme hired a new head of delivery. We help teams like Acme")


async def test_a_preview_that_comes_back_empty_shows_what_a_held_draft_would(db_session):
    rep, contact, sequence, _draft = await scene(db_session)
    await sequence_preview.write(db_session, rep, sequence, PreviewWriteIn(prospect_id=contact))
    run = await db_session.scalar(select(StudioRunRecord).where(StudioRunRecord.request["mode"].astext == "preview"))
    await runs.finish(db_session, run, status="succeeded", output={"pieces": [{"id": "p1", "text": "", "reason": "nothing recent about this company"}]}, error=None, now=soon())
    written = (await sequence_preview.preview(db_session, rep, sequence, PreviewIn(prospect_id=contact))).items[0].written
    assert written.status == "failed" and written.note.startswith("Not written for this person: nothing recent about this company.") and "{{ai:" in written.body


async def test_partnerships_uses_its_own_slot(db_session):
    assert pieces.SLOTS == {"sales": "template_pieces", "partner": "partner.template_pieces"}
    await switch_on(db_session)
    assert await pieces.usable_slot(db_session, "sales") is not None and await pieces.usable_slot(db_session, "partner") is None


async def test_the_template_writer_is_always_told_about_pieces_and_may_use_three(db_session):
    from tests.gtm.test_gtm_template_writer import asked

    rep, _sequence, draft, run, now = await asked(db_session)
    off = await runs._payload_for(db_session, run, now)
    assert (off["ai_piece_syntax"], off["max_ai_pieces"], off["ai_piece_instruction_chars"], off["ai_pieces_on"]) == ("{{ai: instruction}}", 3, [5, 200], False)
    assert (await template_writer.state(db_session, rep)).pieces_ready is False
    await switch_on(db_session)
    payload = await runs._payload_for(db_session, run, now)
    assert (payload["ai_piece_syntax"], payload["max_ai_pieces"], payload["ai_pieces_on"]) == ("{{ai: instruction}}", 3, True)
    state = await template_writer.state(db_session, rep)
    assert state.pieces_ready and state.max_pieces == 3 and "held for you" in state.piece_help

    body = "Hi {{first_name}}, {{ai: one sentence of research on their company or role}} We cut go-live time in half."
    assert template_writer.check("email", "Hello", body) is None
    assert "3 AI pieces at most" in template_writer.check("email", "Hello", body + " {{ai: another line about them}}" * 3)
    assert "in the subject" in template_writer.check("email", "{{ai: a subject for them}}", body)
    assert "isn't a variable or an AI piece" in template_writer.check("email", "Hello", "Hi {{first_name}}, {{their news here}}")
    await template_writer.finish(db_session, run, status="succeeded", output={"body": body, "note": "The research line is written per person; the rest is fixed."}, error=None, now=now)
    seen = await template_writer.read(db_session, rep, draft.id, now + timedelta(seconds=1))
    assert seen.status == "written" and "{{ai: one sentence of research" in seen.body and seen.note.startswith("The research line")
