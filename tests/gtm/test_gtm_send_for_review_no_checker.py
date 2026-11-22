"""Send for review waits for the Checker ONLY when the channel's template really has one (an enabled review step whose agent action is checker and that names an agent). Community answers and Reddit have no checker step: their pieces go straight to review, with no 'Checker hasn't read' refusal, no 'Pick the agent' line and no Re-check. A channel with a checker step still waits. Studio is never called."""
from __future__ import annotations

import uuid
from datetime import date

from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.content_plan import flag, write_myself
from gtm.modules.content_sequences import run_steps
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentStepRecord as Step
from gtm.platform.types import utc_now_naive
from tests.gtm.test_gtm_content_plan_research import _person, switch_flow

PIECES = "/api/v2/content-pieces"
DRAFT = {"kind": "agent", "agent_action": "draft", "studio_agent": "community-answer"}
CHECKER = {"kind": "review", "agent_action": "checker", "studio_agent": "checker-short-formats"}
NO_CHECKER = [{"kind": "theme_request"}, DRAFT, {"kind": "approve"}, {"kind": "publish"}]
WITH_CHECKER = [{"kind": "theme_request"}, DRAFT, CHECKER, {"kind": "approve"}, {"kind": "publish"}]


async def _drafted(db_session, steps, channel="Community answers"):
    owner, owner_headers = await _person(db_session, "marketing", admin=True)
    approver, _ = await _person(db_session, "marketing_head", admin=True)
    row = await switch_flow(db_session, channel, True)
    row.setup = {"template": {"owner_id": str(owner), "approver_ids": [str(approver)], "persona": "Head of Implementation", "motion": "M2 - mid-market, Tier 1", "piece_kind": "post", "rhythm": "weekly", "steps": steps},
                 "template_approval": {"status": "approved", "by": str(approver), "at": "2026-12-01T09:00:00"}}
    run = Run(id=uuid.uuid4(), sequence_id=None, channel_key=flag.norm(channel), period_start=date(2026, 12, 7), publish_on=date(2026, 12, 10), slot_state="to_plan", brief={})
    db_session.add(run)
    await db_session.flush()
    await run_steps.snapshot(db_session, run, [Step(id=uuid.uuid4(), sequence_id=None, position=i, kind=s["kind"], agent="pipeline" if s["kind"] == "agent" else None, user_id=owner, offset_days=i) for i, s in enumerate(steps)])
    now = utc_now_naive()
    await write_myself.write(db_session, run.id, owner, now.date(), now)
    await db_session.refresh(run)
    piece = await db_session.get(ContentPieceRecord, run.piece_id)
    piece.body, piece.approver_id, piece.channel = "Here is a real answer to the thread, long enough to read. " * 3, approver, channel
    run.agent_state, run.agent_message = "drafted", "Drafted by the agent."  # the pipeline made this piece, and nothing has checked it
    await db_session.commit()
    return piece.id, owner_headers


async def test_a_channel_with_no_checker_step_sends_for_review_with_no_waiting_message_and_no_recheck(api, db_session):
    pid, headers = await _drafted(db_session, NO_CHECKER)
    detail = (await api.get(f"{PIECES}/{pid}", headers=headers)).json()
    assert detail["checker_applies"] is False and detail["can_recheck"] is False and detail["recheck_note"] is None  # no 'Pick the agent' line, no Re-check
    sent = await api.post(f"{PIECES}/{pid}/submit", headers=headers)
    assert sent.status_code == 200, sent.text
    assert sent.json()["status"] == "in_review"  # straight to review


async def test_a_channel_with_a_checker_step_still_waits_for_the_checker(api, db_session):
    pid, headers = await _drafted(db_session, WITH_CHECKER)
    detail = (await api.get(f"{PIECES}/{pid}", headers=headers)).json()
    assert detail["checker_applies"] is True
    waiting = await api.post(f"{PIECES}/{pid}/submit", headers=headers)
    assert waiting.status_code == 422 and "Checker hasn't read this draft yet" in waiting.text
