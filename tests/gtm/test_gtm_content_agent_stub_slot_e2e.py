"""S3 on a NULL-sequence new-flow slot: the channel template names the in-CRM stub agent ("stub (test)"); start_due -> start_draft -> build -> finish runs with no Studio, no network, no paid call and no Sequence row.
good lands a draft piece with the template's owner and approver; truncated, malformed and empty each land in Needs attention (S0b) with Studio's reason and nothing retried."""
from __future__ import annotations

from datetime import date, datetime

import pytest
from sqlalchemy import select

from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.content_sequences import agent, agent_binding, agent_gate
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.modules.sourcing.models import StudioRunRecord
from tests.gtm.test_gtm_content_channel_slot_e2e import CHANNEL, _channel_slot
from tests.gtm.test_gtm_content_sequence_agent import _slots

NOW = datetime(2026, 12, 8, 9)


async def _ready(session, mode: str | None):
    owner, approver, row, run = await _channel_slot(session)
    row.setup = {**row.setup, "template": {**row.setup["template"], "steps": [{"kind": "theme_request"}, {"kind": "agent", "studio_agent": agent_binding.STUB}, {"kind": "review"}]}}
    run.notes = f"stub: {mode}" if mode else None
    await _slots(session)
    settings = await agent.load_settings(session)
    settings.event_sweeps = {**(settings.event_sweeps or {}), agent.SWITCH_KEY: True}
    await session.flush()
    return owner, approver, run


async def test_good_lands_a_draft_with_the_templates_people_and_no_sequence(db_session):
    owner, approver, run = await _ready(db_session, None)
    assert await agent.start_due(db_session, date(2026, 12, 8), NOW) == 1
    studio = (await db_session.scalars(select(StudioRunRecord))).all()
    assert len(studio) == 1 and studio[0].status == "succeeded" and studio[0].job_slot == f"{agent_binding.SLOT_PREFIX}stub"  # answered inside the CRM: never left queued for Studio
    assert studio[0].request["studio_agent"] == agent_binding.STUB and studio[0].request["contract_version"] == "1.0"
    payload = await agent.build(db_session, studio[0], NOW)  # the request still builds, and says nothing is sent
    assert (payload["stage"], payload["theme"], payload["sequence"]["channel"], payload["nothing_is_sent"]) == ("draft", "Encore recap", CHANNEL, True)
    await db_session.refresh(run)
    piece = await db_session.get(ContentPieceRecord, run.piece_id)
    assert run.agent_state == "drafted" and run.sequence_id is None, run.agent_message
    assert (piece.status, piece.channel, piece.owner_id, piece.approver_id, piece.posted_url) == ("draft", CHANNEL, owner, approver, None)
    assert "Encore recap" in piece.title and "no agent was called" in piece.body
    assert (await db_session.scalars(select(Sequence))).all() == []


@pytest.mark.parametrize("mode", ["truncated", "malformed", "empty"])
async def test_a_failing_answer_lands_in_needs_attention_and_nothing_is_retried_or_made(db_session, mode):
    _, _, run = await _ready(db_session, mode)
    assert await agent.start_due(db_session, date(2026, 12, 8), NOW) == 1
    studio = (await db_session.scalars(select(StudioRunRecord))).all()
    assert len(studio) == 1 and studio[0].status == "succeeded"  # one run, answered in the CRM, never queued again
    await db_session.refresh(run)
    assert run.agent_state == agent_gate.STATE and (run.agent_message or "").startswith("Needs attention: "), (mode, run.agent_state, run.agent_message)
    assert run.sequence_id is None and (await db_session.scalars(select(Sequence))).all() == []
    assert await agent.start_due(db_session, date(2026, 12, 9), NOW) == 0  # the daily sweep does not retry or spend
    assert len((await db_session.scalars(select(StudioRunRecord))).all()) == 1
