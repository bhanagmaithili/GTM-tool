"""An AI answers slot piece (a run with no sequence): its kind, its checker format and limits, and its approval chain follow the CHANNEL, whatever the template saved before ('post') said. Nothing is sent."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from types import SimpleNamespace

from gtm.modules.content import chains
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_plan import flag, step_person
from gtm.modules.content_sequences import agent, run_template, v2_inputs
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from tests.gtm.factories import make_user
from tests.gtm.test_gtm_content_plan_research import switch_flow

CHANNEL = "AI answers (AEO)"
BRIEF = {"topic": "Why do implementations run late?", "reader": "VP of Professional Services", "angle": "Repeated manual configuration", "proof_points": ["Beacon is an AI implementation platform"]}


async def _slot(session, *, saved_kind="post"):
    author = await make_user(session, role="marketing", name="Harika")
    head = await make_user(session, role="marketing_head", name="Raghav")
    row = await switch_flow(session, CHANNEL, True)
    row.owner_user_id = author
    row.setup = {"template": {"owner_id": str(author), "approver_ids": [str(head)], "persona": "VP", "motion": "M1", "piece_kind": saved_kind, "rhythm": "weekly",
                              "steps": [{"kind": "agent", "agent_action": "draft"}, {"kind": "review", "label": "Author review"}, {"kind": "approve", "label": "Approval"}]},
                 "template_approval": {"status": "approved", "by": str(head), "at": "2026-12-01T09:00:00"}}
    run = Run(id=uuid.uuid4(), sequence_id=None, channel_key=flag.norm(CHANNEL), period_start=date(2026, 12, 7), publish_on=date(2026, 12, 10), slot_state="triggered", theme="T", agent_state="waiting")
    session.add(run)
    await session.flush()
    return author, head, row, run


async def test_a_slot_piece_of_an_ai_answers_channel_is_an_article_whatever_the_saved_template_says(db_session):
    author, head, row, run = await _slot(db_session)
    seq = (await run_template.of_run(db_session, run)).seq
    assert seq.piece_kind == "article" and seq.approver_id == head  # the saved template said "post"
    piece = await agent.ensure_piece(db_session, seq, run, author, datetime(2026, 12, 8, 9))
    assert piece.kind == "article"


async def test_the_checker_reads_that_piece_as_an_answer_of_150_to_600_words(db_session):
    author, head, row, run = await _slot(db_session)
    seq = (await run_template.of_run(db_session, run)).seq
    piece = await agent.ensure_piece(db_session, seq, run, author, datetime(2026, 12, 8, 9))
    src = v2_inputs.Source(channel=CHANNEL, channel_type="ai_answers", step="check", brief=BRIEF, theme="T", kind=piece.kind, old={"approved_facts": [{"fact_id": "u1", "text": "Beacon is an AI platform", "source_id": "s"}], "piece": {"title": "T", "body": "word " * 300}})
    checked = v2_inputs.shape("checker-short-formats", src)
    assert checked["format"] == "community" and checked["limits"] == {"max_words": 600} and checked["allow_links"] is True  # not a 1,300 character post, and not the community variant's 220 words


async def test_the_approval_chain_is_the_channels_own_steps_and_the_approver_can_review_when_his_step_is_current(db_session):
    author, head, row, run = await _slot(db_session)
    seq = (await run_template.of_run(db_session, run)).seq
    piece = await agent.ensure_piece(db_session, seq, run, author, datetime(2026, 12, 8, 9))
    await chains.start(db_session, SimpleNamespace(user_id=author, is_admin=False), piece)
    assert [(c["label"], c["approver_id"], c["role"]) for c in piece.chain] == [("Author review", str(author), "author"), ("Approval", str(head), None)]  # not Writer check + Head approval
    assert piece.chain_step == 0 and piece.approver_id == author
    piece.status = "in_review"
    assert (await step_person.piece_people(db_session, piece))[1] == frozenset({author})  # the author's own step is current: Raghav's is not
    piece.chain_step, piece.approver_id = 1, head
    assert (await step_person.piece_people(db_session, piece))[1] == frozenset({head})  # his step is current: he may approve


async def test_another_channels_piece_still_takes_the_generic_chain(db_session):
    author = await make_user(db_session, role="marketing", name="Writer")
    piece = Piece(id=uuid.uuid4(), kind="post", title="x", channel="LinkedIn company page", body="b", status="draft", author_id=author, owner_id=author, created_at=datetime(2026, 12, 8), updated_at=datetime(2026, 12, 8))
    db_session.add(piece)
    await db_session.flush()
    from gtm.modules.content import new_flow_chain

    assert await new_flow_chain.chain_for(db_session, piece) is None  # no slot run, not an AI answers channel: unchanged


async def test_the_piece_made_for_a_gap_keeps_the_gap_and_a_stale_slot_id_links_nothing(db_session):
    from gtm.modules.marketing_plan.audit_models import AuditRecord, FindingRecord

    author, head, row, run = await _slot(db_session)
    audit = AuditRecord(key="ai_answers", name="AI answers", channel=CHANNEL)
    db_session.add(audit)
    await db_session.flush()
    gap = FindingRecord(audit_id=audit.id, fingerprint="g1", title="Not cited for: x", detail="d", channel=CHANNEL, severity="medium", status="open", meta={"slot_id": str(run.id)})
    other = FindingRecord(audit_id=audit.id, fingerprint="g2", title="Another", detail="d", channel=CHANNEL, severity="medium", status="open", meta={"slot_id": str(uuid.uuid4())})
    db_session.add_all([gap, other])
    await db_session.flush()
    seq = (await run_template.of_run(db_session, run)).seq
    piece = await agent.ensure_piece(db_session, seq, run, author, datetime(2026, 12, 8, 9))
    assert piece.finding_id == gap.id  # 'Answer pages we published' reads this: the piece is linked to its gap, never 'Not linked to a gap'
    run2 = Run(id=uuid.uuid4(), sequence_id=None, channel_key=run.channel_key, period_start=date(2026, 12, 14), publish_on=date(2026, 12, 17), slot_state="triggered", theme="T2", agent_state="waiting")
    db_session.add(run2)
    await db_session.flush()
    assert (await agent.ensure_piece(db_session, seq, run2, author, datetime(2026, 12, 8, 9))).finding_id is None  # a slot no gap named: nothing is linked


async def test_the_person_whose_generic_chain_step_is_current_can_review_it_on_a_slot_piece_too(db_session):
    from gtm.platform.auth import Actor

    author, head, row, run = await _slot(db_session)
    seq = (await run_template.of_run(db_session, run)).seq
    piece = await agent.ensure_piece(db_session, seq, run, author, datetime(2026, 12, 8, 9))
    piece.status, piece.chain_step, piece.approver_id = "in_review", 0, author  # what chains.start sets: the approver column holds the current step's person
    piece.chain = [{"label": "Writer check", "approver_id": str(author), "role": "author"}, {"label": "Head approval", "approver_id": str(head), "role": None}]  # the generic chain a piece made before this fix carries
    from gtm.modules.content import service

    for who, name, role, expect in ((author, "Harika", "marketing", True), (head, "Raghav", "marketing_head", False)):
        item = (await service.items(db_session, Actor(user_id=who, email=f"{name}@beacon.test", name=name, role=role), [piece]))[0]
        assert item.can_review is expect, name  # step one: the author's own sign-off; Raghav's step is not current yet
