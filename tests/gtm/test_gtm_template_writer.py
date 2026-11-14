"""Write the template with AI (Rakesh, 14 Nov 2026): the rep describes a step's template, a Studio agent writes it with the variables in place,
and the answer is checked before the rep sees it. The agent is given nothing about any prospect. Nothing is saved to the sequence."""
from __future__ import annotations

import json
from datetime import timedelta

import pytest
from sqlalchemy import select

from gtm.modules.outreach import drafter
from gtm.modules.sequences import engine, template_writer
from gtm.modules.sequences.models import StepRecord, TemplateDraftRecord
from gtm.modules.sequences.template_schemas import TemplateAsk
from gtm.modules.sourcing import run_failures, runs
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, NotFound
from tests.gtm.test_gtm_outreach import email_step, rep_actor, sequence_with

ASK = TemplateAsk(channel="email", description="A short second follow-up for ops leaders who went quiet, friendly, ends with a question.", step_number=2)


async def scene(session, *, on: bool = True):
    rep = await rep_actor(session)
    sequence = await sequence_with(session, rep, [email_step(), email_step(2)])
    if on:
        slot = await session.get(StudioJobSlotRecord, template_writer.SLOT)
        slot.studio_id, slot.enabled = "agent-template-writer", True
        await session.flush()
    return rep, sequence


async def asked(session, body: TemplateAsk = ASK):
    rep, sequence = await scene(session)
    now = engine.now_utc()
    draft = await template_writer.ask(session, rep, sequence, body, now)
    run = await session.scalar(select(StudioRunRecord).where(StudioRunRecord.job_slot == template_writer.SLOT))
    return rep, sequence, draft, run, now


async def test_it_ships_off_and_says_so(db_session):
    rep, sequence = await scene(db_session, on=False)
    slot = await db_session.get(StudioJobSlotRecord, template_writer.SLOT)
    assert (slot.kind, slot.enabled, slot.studio_id) == ("agent", False, "6af7b7309493cb2f05834a98")
    state = await template_writer.state(db_session, rep)
    assert state.ready is False and state.why_not == template_writer.OFF
    # The variables are there whatever the switch says: View variables doesn't need the writer.
    assert [one.key for one in state.variables] == ["first_name", "last_name", "company", "title", "sender_first_name", "sender_name"]
    with pytest.raises(Conflict):
        await template_writer.ask(db_session, rep, sequence, ASK, engine.now_utc())
    assert await db_session.scalar(select(StudioRunRecord.id).where(StudioRunRecord.job_slot == template_writer.SLOT)) is None


async def test_asking_queues_one_run_and_the_agent_is_given_no_prospect(db_session):
    rep, _sequence, draft, run, now = await asked(db_session)
    assert draft.status == "writing" and run.status == "queued" and run.started_by_id == rep.user_id
    assert run.request == {"mode": "template", "template_id": str(draft.id)}

    payload = await runs._payload_for(db_session, run, now)

    assert payload["description"] == ASK.description and payload["channel"] == "email" and payload["step_number"] == 2 and payload["is_reply_in_thread"] is False
    assert [one["key"] for one in payload["variables"]] == ["first_name", "last_name", "company", "title", "sender_first_name", "sender_name"]
    assert payload["variable_syntax"] == "{{key}}" and payload["team_prompt"].strip() and payload["limits"]["body_max_words"] == 150
    assert set(payload) == {"mode", "request_id", "channel", "description", "step_number", "is_reply_in_thread", "variables", "variable_syntax", "team_prompt", "limits", "beacon_facts", "proof_points", "workspace", "writing_rules", "ai_piece_syntax", "max_ai_pieces", "ai_piece_instruction_chars", "ai_pieces_on"}
    # What Beacon does comes from the same place the message writer's does (14 Nov): the sales library and the writing rules.
    assert payload["workspace"] == "sales" and payload["beacon_facts"] == (await drafter.library_for(db_session, "sales"))["beacon_facts"]
    assert payload["writing_rules"]["plain_rules"] and "banned_phrases" in payload["writing_rules"]
    assert not any(word in json.dumps(payload).lower() for word in ("contact_id", "account_id", "prospect_id", "context", "signals"))


async def test_a_good_answer_is_offered_and_nothing_is_saved_to_the_sequence(db_session):
    rep, sequence, draft, run, now = await asked(db_session)
    before = [(step.subject, step.body) for step in await engine.steps_of(db_session, (await db_session.scalar(select(StepRecord.version_id).where(StepRecord.sequence_id == sequence))))]

    await runs.finish(db_session, run, status="succeeded", output={"request_id": str(draft.id), "subject": "Still on your list, {{first_name}}?", "body": "Hi {{first_name}},\n\nIs {{company}} still looking at this?\n\n{{sender_first_name}}", "note": ""}, error=None, now=now)

    seen = await template_writer.read(db_session, rep, draft.id, now)
    assert (seen.status, seen.subject, seen.note) == ("written", "Still on your list, {{first_name}}?", None) and "{{company}}" in seen.body
    after = [(step.subject, step.body) for step in await engine.steps_of(db_session, (await db_session.scalar(select(StepRecord.version_id).where(StepRecord.sequence_id == sequence))))]
    assert after == before


async def test_a_reply_in_the_thread_and_a_linkedin_note_have_no_subject(db_session):
    _rep, _sequence, draft, run, now = await asked(db_session, TemplateAsk(channel="email", description="A gentle nudge in the same thread.", step_number=2, in_thread=True))
    # The agent's bare object may also arrive under a key, as the drafter's can.
    await template_writer.finish(db_session, run, status="succeeded", output={"template": {"request_id": str(draft.id), "subject": "Re: something", "body": "Hi {{first_name}}, any thoughts?", "note": ""}}, error=None, now=now)
    row = await db_session.get(TemplateDraftRecord, draft.id)
    assert (row.status, row.subject) == ("written", None)


@pytest.mark.parametrize("output,why", [
    ({"body": "Hi {{first_name}}, I saw {{recent_news}}."}, "a variable that doesn't exist: {{recent_news}}"),
    ({"body": "Hi [First name], worth a call?"}, "left a gap to fill by hand: [First name]"),
    ({"body": "Hi {{first_name}}, {{their latest news}}"}, "braces for something that isn't a variable"),
    ({}, "The writer gave no words."),
])  # fmt: skip
async def test_an_answer_that_is_not_a_usable_template_is_refused_with_the_reason(db_session, output, why):
    rep, _sequence, draft, run, now = await asked(db_session)
    await template_writer.finish(db_session, run, status="succeeded", output=output, error=None, now=now)
    seen = await template_writer.read(db_session, rep, draft.id, now)
    assert seen.status == "failed" and seen.body is None and why in seen.note


@pytest.mark.parametrize("said,shown", [
    ("Please provide a credible prospect-specific angle and what Beacon helps teams do.", "A credible prospect-specific angle and what Beacon helps teams do."),
    ("The description doesn't say who it is for.", "The description doesn't say who it is for."),
    ("Please tell me who the audience is", "Who the audience is"),
    ("Please provide", template_writer.NO_REASON),
])  # fmt: skip
async def test_a_decline_is_not_a_failure_and_says_what_is_missing_not_please_provide(db_session, said, shown):
    rep, sequence, draft, run, now = await asked(db_session)
    await template_writer.finish(db_session, run, status="succeeded", output={"body": "", "note": said}, error=None, now=now)
    seen = await template_writer.read(db_session, rep, draft.id, now)
    assert (seen.status, seen.body, seen.note) == ("declined", None, shown)
    # The rep adds what was missing and asks again: a new request with both, up to 2,000 characters.
    again = await template_writer.ask(db_session, rep, sequence, TemplateAsk(channel="email", description=f"{ASK.description}\n\nMore detail: Beacon cuts implementation time for PS teams.", step_number=2), now)
    assert again.status == "writing" and again.id != draft.id


async def test_what_the_writer_says_beside_a_template_it_wrote_is_kept(db_session):
    rep, _sequence, draft, run, now = await asked(db_session)
    await template_writer.finish(db_session, run, status="succeeded", output={"body": "Hi {{first_name}}, worth a look?", "note": "A template is the same for everyone, so it has no research on each person."}, error=None, now=now)
    seen = await template_writer.read(db_session, rep, draft.id, now)
    assert (seen.status, seen.note) == ("written", "A template is the same for everyone, so it has no research on each person.")


async def test_a_connection_note_over_300_characters_is_refused(db_session):
    rep, _sequence, draft, run, now = await asked(db_session, TemplateAsk(channel="linkedin_connect", description="A connection note for a head of operations.", step_number=1))
    await template_writer.finish(db_session, run, status="succeeded", output={"body": "Hi {{first_name}}, " + "x" * 300}, error=None, now=now)
    assert "300 characters at most" in (await template_writer.read(db_session, rep, draft.id, now)).note


async def test_a_failed_run_or_no_answer_says_so_and_only_the_asker_can_read_it(db_session):
    rep, _sequence, draft, run, now = await asked(db_session)
    other = Actor(user_id=(await rep_actor(db_session)).user_id, email="other@beacon.li", name="Other Rep", role="ae")
    with pytest.raises(NotFound):
        await template_writer.read(db_session, other, draft.id, now)
    # Ten minutes with nothing back reads as failed, so it can be asked for again.
    late = await template_writer.read(db_session, rep, draft.id, now + timedelta(minutes=11))
    assert (late.status, late.note) == ("failed", template_writer.NO_ANSWER)
    run.error = "Studio is down."
    await run_failures.after_failure(db_session, run, now)
    assert (await template_writer.read(db_session, rep, draft.id, now)).note == "Studio is down."


async def test_nobody_asks_while_viewing_as_someone_else(db_session):
    rep, sequence = await scene(db_session)
    viewing = Actor(user_id=rep.user_id, email=rep.email, name=rep.name, role=rep.role, impersonated_by=rep.user_id)
    assert (await template_writer.state(db_session, viewing)).ready is False
    with pytest.raises((Conflict, Forbidden)):  # editing a sequence is already refused while viewing as someone else
        await template_writer.ask(db_session, viewing, sequence, ASK, engine.now_utc())
