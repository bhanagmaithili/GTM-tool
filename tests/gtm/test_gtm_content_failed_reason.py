# ruff: noqa: F811
"""A failed or partial Studio answer with ``errors[]`` shows Studio's OWN words on the run's agent note and on the piece's History (it used to say only "Studio marked the run failed.").
A fail-fast input check (usage.agent_calls == 0) says no model call was made; a run that made calls does not say "spent nothing". No errors[] -> today's plain text. No Studio call, no network."""
from __future__ import annotations

import json
from datetime import timedelta

from sqlalchemy import select

from gtm.modules.content.models import ContentPieceEventRecord
from gtm.modules.sourcing import results
from tests.gtm.spend_cap_helpers import allow_real_agents  # noqa: F401
from tests.gtm.test_gtm_content_null_sequence_flow import NOW, _queued, duck_seq  # noqa: F401  (duck_seq is a fixture)

WORDS = "input too large 92093 > 60000"


def _envelope(status: str, errors: list[str], calls: int | None) -> dict:
    usage = {} if calls is None else {"agent_calls": calls}
    return {"workflow": "Mkt v2 Longform", "contract_version": "1.0", "status": status, "errors": errors, "result": None, "usage": usage}


async def _notes(db_session, run, studio):
    await db_session.refresh(studio)
    await db_session.refresh(run)
    piece_id = run.piece_id
    events = (await db_session.scalars(select(ContentPieceEventRecord).where(ContentPieceEventRecord.piece_id == piece_id))).all() if piece_id else []
    return studio, run.agent_message or "", [e.body for e in events]


async def _post(api, db_session, monkeypatch, body_for, **extra):
    run, studio = await _queued(api, db_session, monkeypatch)
    studio.status, studio.started_at = "running", NOW
    body = {"crm_run_id": str(studio.id), **body_for(studio), **extra}
    await results.receive(db_session, body, NOW + timedelta(minutes=1))
    return run, studio


async def test_a_failed_envelope_with_errors_puts_studios_words_on_the_note_and_history(api, db_session, monkeypatch, duck_seq):
    env = _envelope("failed", [WORDS], 0)
    run, studio = await _post(api, db_session, monkeypatch, lambda s: {**env, "status": "failed", "output": json.dumps(env)})
    studio, note, history = await _notes(db_session, run, studio)
    assert studio.status == "failed" and WORDS in studio.error and "before any model call" in studio.error
    assert WORDS in note or any(WORDS in line for line in history) or WORDS in (run.agent_message or "")
    assert "Studio marked the run failed" not in studio.error


async def test_a_double_encoded_output_is_read_the_same_way(api, db_session, monkeypatch, duck_seq):
    env = _envelope("failed", ["field: brief"], 0)
    run, studio = await _post(api, db_session, monkeypatch, lambda s: {"status": "failed", "output": json.dumps(json.dumps(env))})
    studio, note, _ = await _notes(db_session, run, studio)
    assert "field: brief" in studio.error and "field: brief" in note


async def test_a_failed_run_that_made_agent_calls_does_not_say_nothing_was_spent(api, db_session, monkeypatch, duck_seq):
    env = _envelope("failed", ["section 4 could not be written"], 7)
    run, studio = await _post(api, db_session, monkeypatch, lambda s: {**env, "usage": {"agent_calls": 7}, "output": json.dumps(env)})
    studio, note, _ = await _notes(db_session, run, studio)
    assert "section 4 could not be written" in studio.error and "before any model call" not in studio.error
    assert "or spent" not in note  # spent=True once agent_calls > 0
    assert "Nothing was retried" in note


async def test_a_failed_envelope_without_errors_keeps_the_plain_text(api, db_session, monkeypatch, duck_seq):
    run, studio = await _post(api, db_session, monkeypatch, lambda s: {"status": "failed"})
    studio, note, _ = await _notes(db_session, run, studio)
    assert studio.error == "Studio marked the run failed."


async def test_an_envelope_with_an_empty_errors_list_keeps_the_plain_text_too(api, db_session, monkeypatch, duck_seq):
    env = _envelope("failed", [], 0)
    run, studio = await _post(api, db_session, monkeypatch, lambda s: {**env, "output": json.dumps(env)})
    assert (await _notes(db_session, run, studio))[0].error == "Studio marked the run failed."


async def test_the_answers_own_error_text_still_wins(api, db_session, monkeypatch, duck_seq):
    env = _envelope("failed", [WORDS], 0)
    run, studio = await _post(api, db_session, monkeypatch, lambda s: {**env, "error": "Studio is down", "output": json.dumps(env)})
    assert (await _notes(db_session, run, studio))[0].error == "Studio is down"


async def test_a_partial_envelope_with_errors_is_shown_as_partly_finished(api, db_session, monkeypatch, duck_seq):
    env = _envelope("partial", ["output: meta_description over 155 characters"], 16)
    env["result"] = {"title": "T", "body_md": "B"}
    run, studio = await _post(api, db_session, monkeypatch, lambda s: {**env, "usage": {"agent_calls": 16}, "output": json.dumps(env)})
    studio, note, history = await _notes(db_session, run, studio)
    assert "meta_description over 155 characters" in (studio.error or "") + note + " ".join(history)
    assert "Studio only partly finished" in (studio.error or "") + note + " ".join(history)


def test_the_reader_alone_reports_each_case():
    def incoming(body):
        got = results.read_body({"crm_run_id": "11111111-1111-1111-1111-111111111111", **body})
        return got, results.studio_words(got, {"crm_run_id": "x", **body})

    assert incoming({"status": "failed", "errors": [WORDS], "usage": {"agent_calls": 0}})[1] == f"Studio rejected the input before any model call: {WORDS}"
    assert incoming({"status": "failed", "errors": [WORDS], "usage": {"agent_calls": 3}})[1] == WORDS
    assert incoming({"status": "failed", "errors": ["a", "b"]})[1] == "a; b"
    assert incoming({"status": "failed"})[1] is None
    assert incoming({"status": "failed", "error": "own", "errors": ["a"]})[1] is None
    assert incoming({"status": "succeeded", "errors": ["a"], "output": {"x": 1}})[1] is None
    assert incoming({"status": "partial", "errors": ["a"]})[1] == "Studio only partly finished: a"
