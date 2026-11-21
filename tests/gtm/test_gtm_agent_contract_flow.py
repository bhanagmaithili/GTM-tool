"""Slice 0b through the real run: a new-flow channel's bad Studio answer becomes ONE visible state, "Needs attention", with Studio's own reason and a Draft task for a person, never retried or spent; a good answer still lands; an old channel keeps today's "failed". Studio is never called."""
from __future__ import annotations

from datetime import date, datetime

import pytest
from sqlalchemy import select

from gtm.modules.content.models import ContentPieceEventRecord, ContentPieceRecord
from gtm.modules.content_sequences import agent, agent_binding, run_steps, runner
from gtm.modules.marketing_plan import channel_template
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from tests.gtm import studio_answers as fx
from tests.gtm.test_gtm_content_sequence_agent import BASE, _on, _setup, _slots, _the_run

NOW = datetime(2026, 11, 18, 9)


async def _queued(api, db_session, monkeypatch, new_flow: bool):
    async def on(session, seq):
        return new_flow

    async def setup_of(session, seq):  # S3 hard guard: a new-flow run uses only the agent its channel template names (a named, ready Studio agent here), never the old sequence's
        return {"template": {"steps": [{"kind": "theme_request"}, {"kind": "agent", "studio_agent": "real"}, {"kind": "review"}]}}

    monkeypatch.setattr(run_steps, "new_flow_on", on)
    monkeypatch.setattr(agent_binding, "_setup_of", setup_of)
    monkeypatch.setattr(channel_template, "STUDIO_AGENTS", (("real", "Real"),))
    sid, _, mine, _, admin = await _setup(api, db_session)
    await _slots(db_session)
    db_session.add(StudioJobSlotRecord(key="marketing.agent.real", kind="agent", schedule="", enabled=True, studio_id="id-real"))
    await db_session.flush()
    await _on(api, admin)
    await runner.sweep(db_session, date(2026, 11, 18))
    run = await _the_run(api, mine, sid)
    await api.patch(f"{BASE}/runs/{run['id']}", headers=mine, json={"theme": "handover"})
    assert (await api.post(f"{BASE}/runs/{run['id']}/draft", headers=mine)).json()["agent_state"] == "queued"
    studio = (await db_session.scalars(select(StudioRunRecord))).one()
    return sid, mine, studio


@pytest.mark.parametrize("answer, reason", [(fx.TRUNCATED_NO_STATUS_CHANGE, "cut off"), (fx.TRUNCATED, "output was cut off"), (fx.EMPTY_BODY, "no draft text"), (fx.NO_TITLE, "no title"), (fx.FAILED_MISSING, "brief: topic"), (fx.MALFORMED, "could not be read")])
async def test_a_bad_answer_on_a_new_flow_channel_is_needs_attention_with_studios_reason(api, db_session, monkeypatch, answer, reason):
    sid, mine, studio = await _queued(api, db_session, monkeypatch, True)
    await agent.finish(db_session, studio, status="succeeded", output=fx.as_string(answer) if isinstance(answer, dict) else answer, error=None, now=NOW)
    run = await _the_run(api, mine, sid)
    assert run["agent_state"] == "needs_attention" and run["agent_message"].startswith("Needs attention: ") and reason in run["agent_message"] and "Nothing was retried or spent" in run["agent_message"]
    piece = await db_session.get(ContentPieceRecord, __import__("uuid").UUID(run["piece_id"]))
    assert piece.body == ""  # never taken as a draft
    comments = (await db_session.scalars(select(ContentPieceEventRecord).where(ContentPieceEventRecord.piece_id == piece.id))).all()
    assert any(c.body.startswith("Needs attention: ") for c in comments)
    items = (await api.get("/api/v2/tasks/queue?scope=mine&status=open", headers=mine)).json()["items"]
    assert sum("Draft the post" in t["title"] for t in items) == 1  # the step is a task for a person
    assert len((await db_session.scalars(select(StudioRunRecord))).all()) == 1  # nothing was queued again
    assert (await api.post(f"{BASE}/runs/{run['id']}/draft", headers=mine)).json()["agent_state"] == "queued"  # only a person's click draws a new run


async def test_a_good_answer_and_an_envelope_answer_still_land_as_drafts(api, db_session, monkeypatch):
    sid, mine, studio = await _queued(api, db_session, monkeypatch, True)
    await agent.finish(db_session, studio, status="succeeded", output=fx.as_string(fx.GOOD_ENVELOPE), error=None, now=NOW)
    run = await _the_run(api, mine, sid)
    assert run["agent_state"] == "drafted"
    piece = await db_session.get(ContentPieceRecord, __import__("uuid").UUID(run["piece_id"]))
    assert piece.title == "Closing the handover gap" and piece.body.startswith("Implementation teams")


async def test_an_old_channel_keeps_todays_failed_message(api, db_session, monkeypatch):
    sid, mine, studio = await _queued(api, db_session, monkeypatch, False)
    await agent.finish(db_session, studio, status="succeeded", output=fx.as_string(fx.EMPTY_BODY), error=None, now=NOW)
    run = await _the_run(api, mine, sid)
    assert run["agent_state"] == "failed" and "Needs attention" not in run["agent_message"] and "task was made for a person" in run["agent_message"]


async def test_a_too_short_draft_lands_normally_with_the_length_warning_on_the_piece(api, db_session, monkeypatch):
    sid, mine, studio = await _queued(api, db_session, monkeypatch, True)
    await agent.finish(db_session, studio, status="succeeded", output=fx.as_string(fx.TOO_SHORT), error=None, now=NOW)
    run = await _the_run(api, mine, sid)
    assert run["agent_state"] == "drafted"  # a warning, not Needs attention
    piece = await db_session.get(ContentPieceRecord, __import__("uuid").UUID(run["piece_id"]))
    assert piece.body == "Too short."
    comments = (await db_session.scalars(select(ContentPieceEventRecord).where(ContentPieceEventRecord.piece_id == piece.id))).all()
    assert any("Warning: Length 10 is below the 200 minimum for Piece." in c.body for c in comments)
