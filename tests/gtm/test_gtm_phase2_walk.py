"""End-to-end WALK of the two pilot channels' pieces, shaped like production: a slot piece (a run with no sequence) of the AI answers channel with the saved template that said 'post', and the Website fix piece (its walk belongs to hand D). People as in production: Harika author and owner,
Vinay researcher (and the one who clicks Add to Plan), Raghav approver. At each step: the piece kind, the checker's format and limits, who may edit, send, review and post, who has it in To approve (the My day queue), and that the publish step and the track step exist. Nothing is sent."""
from __future__ import annotations

import uuid
from datetime import date, datetime

from gtm.modules.content import chains, queues, service
from gtm.modules.content_plan import flag
from gtm.modules.content_sequences import agent, run_template, v2_inputs
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.marketing_plan import channel_template
from gtm.platform.auth import Actor
from tests.gtm.factories import make_user
from tests.gtm.test_gtm_content_plan_research import switch_flow

BRIEF = {"topic": "Why do implementations run late?", "reader": "VP of Professional Services", "angle": "Repeated manual configuration", "proof_points": ["Beacon is an AI implementation platform"]}
FACTS = [{"fact_id": "u1", "text": "Beacon is an AI implementation platform", "source_id": "s"}]


def _actor(uid, name, role="marketing"):
    return Actor(user_id=uid, email=f"{name.lower()}@beacon.test", name=name, role=role)


async def _people(session):
    harika, vinay, raghav = (await make_user(session, role="marketing", name="Harika"), await make_user(session, role="marketing", name="Vinay"), await make_user(session, role="marketing_head", name="Raghav"))
    return {"harika": harika, "vinay": vinay, "raghav": raghav}, {"harika": _actor(harika, "Harika"), "vinay": _actor(vinay, "Vinay"), "raghav": _actor(raghav, "Raghav", "marketing_head")}


async def _flags(session, actors, piece):
    """name -> (can_edit, can_submit, can_review, can_post) read the way the piece page reads them, plus who has it in To approve."""
    got = {n: (lambda it: (it.can_edit, it.can_submit, it.can_review, it.can_post))((await service.items(session, a, [piece]))[0]) for n, a in actors.items()}
    waiting = {n for n, a in actors.items() if piece.id in {p.id for p in await queues.to_approve(session, a.user_id)}}
    return got, waiting


async def test_walk_ai_answers_slot_piece(db_session):
    ids, actors = await _people(db_session)
    row = await switch_flow(db_session, "AI answers (AEO)", True)
    row.owner_user_id, row.approver_user_id = ids["harika"], ids["raghav"]
    template = channel_template.defaults_for("ai_answers").model_copy(update={"owner_id": ids["harika"], "approver_ids": [ids["raghav"]], "persona": "VP", "motion": "M1", "piece_kind": "post"})  # a template saved before the fix said post
    row.setup = {"template": channel_template.stored(template), "sections": {"People": {"researcher": str(ids["vinay"]), "approvers": [str(ids["raghav"])]}}, "template_approval": {"status": "approved", "by": str(ids["raghav"]), "at": "2026-12-01T09:00:00"}}
    run = Run(id=uuid.uuid4(), sequence_id=None, channel_key=flag.norm("AI answers (AEO)"), period_start=date(2026, 12, 7), publish_on=date(2026, 12, 10), slot_state="triggered", theme="T", agent_state="waiting")
    db_session.add(run)
    await db_session.flush()
    got = await run_template.of_run(db_session, run)
    labels = [s.label for s in got.steps]
    assert "Publish" in labels and "Track results" in labels  # the publish step and the track step are on the run
    piece = await agent.ensure_piece(db_session, got.seq, run, ids["harika"], datetime(2026, 12, 8, 9))
    assert piece.kind == "article"
    src = v2_inputs.Source(channel="AI answers (AEO)", channel_type="ai_answers", step="check", brief=BRIEF, theme="T", kind=piece.kind, old={"approved_facts": FACTS, "piece": {"title": "T", "body": "word " * 300}})
    checked = v2_inputs.shape("checker-short-formats", src)
    assert checked["format"] == "community" and checked["limits"] == {"max_words": 600} and checked["allow_links"] is True  # the live checker takes only social, community, email and script; KNOWN RISK: community's tone rules are untested on an answer

    flags, waiting = await _flags(db_session, actors, piece)  # draft: the author edits and sends; nobody else may act
    assert flags == {"harika": (True, True, False, False), "vinay": (False, False, False, False), "raghav": (False, False, False, False)} and waiting == set()

    await chains.start(db_session, actors["harika"], piece)  # sent for review: the channel's own steps
    piece.status = "in_review"
    assert [(c["label"], c["approver_id"]) for c in piece.chain] == [("Author review", str(ids["harika"])), ("Approval", str(ids["raghav"]))]
    flags, waiting = await _flags(db_session, actors, piece)  # step 1, Author review: the author signs it off
    assert flags["harika"][2] is True and flags["raghav"][2] is False and flags["vinay"][2] is False and waiting == {"harika"}

    await chains.approve(db_session, actors["harika"], piece)  # step 2, Approval: Raghav
    flags, waiting = await _flags(db_session, actors, piece)
    assert piece.status == "in_review" and piece.chain_step == 1 and flags["raghav"][2] is True and flags["harika"][2] is False and flags["vinay"][2] is False and waiting == {"raghav"}

    assert await chains.approve(db_session, actors["raghav"], piece) is True  # the last step: the piece is approved (the route then sets the status)
    piece.status = "approved"  # the publisher makes it live (by hand), never the other people
    flags, waiting = await _flags(db_session, actors, piece)
    publisher = await queues.publisher_of(db_session, piece)
    assert waiting == set() and publisher in (ids["harika"], ids["raghav"]) and [n for n, f in flags.items() if f[3]] and all(f[2] is False for f in flags.values())
    assert any(f[3] for n, f in flags.items() if ids[n] == publisher)  # the person who makes it live can post it
