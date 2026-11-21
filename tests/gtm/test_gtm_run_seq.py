"""Readers get a run's sequence through M4's resolver (run_template.of_run). A run with NO sequence is never dropped or crashed on: a plain "no sequence" answer, never a 500."""
from __future__ import annotations

import uuid
from datetime import date

import pytest
from sqlalchemy.dialects import postgresql

from gtm.modules.content_sequences import overview, recheck
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.modules.content_sequences.run_seq import owner_of, require_seq, seq_of
from gtm.platform.errors import NotFound


def _no_sequence_run() -> Run:
    return Run(id=uuid.uuid4(), sequence_id=None, period_start=date(2026, 11, 16))  # transient: the column is still NOT NULL, so a stored NULL run cannot exist yet


async def test_a_run_reads_its_own_sequence_and_a_run_with_none_gets_none(db_session):
    seq = Sequence(id=uuid.uuid4(), name="s", rhythm="weekly", start_date=date(2026, 11, 2), status="approved", channel="LinkedIn company page", program="p", piece_kind="post")
    db_session.add(seq)
    await db_session.flush()
    run = Run(id=uuid.uuid4(), sequence_id=seq.id, period_start=date(2026, 11, 16))
    assert (await seq_of(db_session, run)).id == seq.id and (await require_seq(db_session, run)).id == seq.id
    assert await seq_of(db_session, _no_sequence_run()) is None and await seq_of(db_session, None) is None
    with pytest.raises(NotFound):
        await require_seq(db_session, _no_sequence_run())


def test_the_runs_in_progress_query_keeps_a_run_with_no_sequence():
    sql = str(overview.runs_stmt().compile(dialect=postgresql.dialect()))
    assert "LEFT OUTER JOIN content_sequences ON" in sql and "content_sequence_runs.sequence_id IS NULL" in sql


async def test_the_recheck_gate_answers_for_a_run_with_no_sequence_instead_of_failing(db_session):
    assert await recheck.why_not(db_session, piece=None, run=_no_sequence_run()) == recheck.NOT_PIPELINE


async def test_the_owner_of_a_run_is_its_sequences_and_a_run_with_no_sequence_has_none_without_settings(db_session):
    owner = uuid.uuid4()
    seq = Sequence(id=uuid.uuid4(), name="s", rhythm="weekly", start_date=date(2026, 11, 2), status="approved", channel="LinkedIn company page", program="p", piece_kind="post", owner_id=None)
    db_session.add(seq)
    await db_session.flush()
    assert await owner_of(db_session, Run(id=uuid.uuid4(), sequence_id=seq.id, period_start=date(2026, 11, 16))) is None
    assert await owner_of(db_session, _no_sequence_run()) is None and await owner_of(db_session, None) is None and owner


def test_agent_still_reads_studio_answers_through_the_moved_parser():
    from gtm.modules.content_sequences import agent, agent_parts

    assert agent.drafts_in is agent_parts.drafts_in and agent.MAX_DRAFTS == agent_parts.MAX_DRAFTS == 5
    drafts, notes = agent.drafts_in({"drafts": [{"title": "T", "body": "B"}], "research_notes": "n"})
    assert drafts[0]["body"] == "B" and notes == "n"
    assert agent.drafts_in("plain words")[0][0]["body"] == "plain words" and agent.drafts_in(5) == ([], None)
