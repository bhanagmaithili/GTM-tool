"""A channel whose package stage is intentionally EMPTY (its agent plan has no packager: Prebuilt demo videos, YouTube, Community answers, Reddit) is posted by hand. After final approval the piece page, the Plan lane and Package again must not say 'Not packaged', offer a retry or raise Needs attention. A channel whose plan HAS a packager (Blog articles) still says it. Studio is never called."""
from __future__ import annotations

import uuid
from datetime import date

import pytest

from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.content_plan import flag, lane, slots, write_myself
from gtm.modules.content_publish import service as publish
from gtm.modules.content_sequences import package_again, package_state, run_steps
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentStepRecord as Step
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import make_user
from tests.gtm.test_gtm_content_plan_research import switch_flow

REFUSED = "Approved. Not packaged: Pick the agent for this step first."
LIVE_STEPS = [{"kind": "theme_request"}, {"kind": "agent", "agent_action": "draft", "studio_agent": "script-drafter"}, {"kind": "review", "agent_action": "checker", "studio_agent": "checker-short-formats"}, {"kind": "approve"}, {"kind": "publish"}]  # a Live channel: drafter and checker named, NO packager


async def _approved(session, channel):
    owner = await make_user(session, role="marketing", name="Owner")
    approver = await make_user(session, role="marketing_head", name="Approver")
    row = await switch_flow(session, channel, True)
    row.setup = {"template": {"owner_id": str(owner), "approver_ids": [str(approver)], "persona": "Head of Implementation", "motion": "M2 - mid-market, Tier 1", "piece_kind": "post", "rhythm": "weekly", "steps": LIVE_STEPS},
                 "template_approval": {"status": "approved", "by": str(approver), "at": "2026-12-01T09:00:00"}}
    run = Run(id=uuid.uuid4(), sequence_id=None, channel_key=flag.norm(channel), period_start=date(2026, 12, 7), publish_on=date(2026, 12, 10), slot_state="to_plan", brief={})
    session.add(run)
    await session.flush()
    template = [Step(id=uuid.uuid4(), sequence_id=None, position=i, kind=s["kind"], agent="pipeline" if s["kind"] == "agent" else None, user_id=owner, offset_days=i) for i, s in enumerate(LIVE_STEPS)]
    await run_steps.snapshot(session, run, template)
    now = utc_now_naive()
    await write_myself.write(session, run.id, owner, now.date(), now)  # the slot has its piece
    await session.refresh(run)
    piece = await session.get(ContentPieceRecord, run.piece_id)
    piece.status, piece.channel = "approved", channel
    run.agent_state, run.agent_message = "drafted", REFUSED  # the approve hook found no package agent on the Publish step
    await session.flush()
    return run, piece


@pytest.mark.parametrize("channel", ["Prebuilt demo videos", "YouTube", "Community answers", "Reddit and communities"])
async def test_a_posted_by_hand_channel_says_nothing_about_packaging(db_session, channel):
    run, piece = await _approved(db_session, channel)
    assert await package_state.posted_by_hand(db_session, channel) is True
    item = await slots.one(db_session, run.id)
    assert (item.lane, item.note) == ("done", lane.BY_HAND)  # Done, a person posts it: no needs-attention lane
    assert await publish.agent_note_of(db_session, piece.id) is None  # no "Not packaged" line on the piece page
    from gtm.modules.content_sequences.run_seq import seq_of

    refused = await package_again.start(db_session, await seq_of(db_session, run), run, [], utc_now_naive())
    assert refused is not None and "posted by hand" in refused  # and no retry


async def test_a_channel_whose_plan_has_a_packager_still_says_not_packaged_and_offers_the_retry(db_session):
    run, piece = await _approved(db_session, "Blog articles")
    assert await package_state.posted_by_hand(db_session, "Blog articles") is False
    item = await slots.one(db_session, run.id)
    assert item.lane == "needs_attention" and item.note == "Not packaged: Pick the agent for this step first."
    assert await publish.agent_note_of(db_session, piece.id) == "Not packaged: Pick the agent for this step first."
    assert await package_state.posted_by_hand(db_session, None) is False  # no channel, no plan: still a gap worth saying


@pytest.mark.parametrize(("channel", "says"), [("Prebuilt demo videos", False), ("Blog articles", True)])
async def test_approving_on_a_posted_by_hand_channel_writes_no_not_packaged_history_but_a_channel_with_a_packager_still_does(db_session, channel, says):
    from sqlalchemy import select

    from gtm.modules.content.models import ContentPieceEventRecord
    from gtm.modules.content_sequences import stage_gate
    from gtm.modules.content_sequences.run_seq import seq_of

    run, piece = await _approved(db_session, channel)
    run.agent_message = "Drafted."  # before the approve hook runs
    before = len((await db_session.scalars(select(ContentPieceEventRecord).where(ContentPieceEventRecord.piece_id == piece.id))).all())
    handled = await stage_gate.package_new_flow(db_session, await seq_of(db_session, run), run, piece, utc_now_naive(), "marketing.content.pipeline")
    assert handled is True
    events = (await db_session.scalars(select(ContentPieceEventRecord).where(ContentPieceEventRecord.piece_id == piece.id))).all()
    said = [e.body for e in events if (e.body or "").startswith("Approved. Not packaged")]
    assert bool(said) is says and (run.agent_message.startswith("Approved. Not packaged") is says)
    assert len(events) == before + (1 if says else 0)  # a posted-by-hand channel: no run message and no History line at all
