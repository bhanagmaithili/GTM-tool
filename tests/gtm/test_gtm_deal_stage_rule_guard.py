"""The demo and Qualified lead rule shares the sending job's minute (app/tasks/sequence_runner). Whatever it raises, sending still runs, and nothing the rule
had half done is kept (Build's finding on train 486, 20 Nov 2026)."""
from __future__ import annotations

import logging

import pytest
from sqlalchemy import select, text

from app.tasks import sequence_runner
from gtm.modules.outreach import deal_stage_rule as rule
from gtm.modules.sequences import sending
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.tools import deal_stage_rule as tool
from tests.gtm.test_gtm_deal_stage_rule import _fresh, _scene
from tests.gtm.test_gtm_outreach import now


async def _half_done_then(session, failure) -> None:
    """A rule that pauses someone and then fails, as a bug or a bad row part-way through a pass would."""
    row = await session.scalar(select(EnrollmentRecord).where(EnrollmentRecord.status == "active").limit(1))
    row.status, row.pause_reason = "paused", "half done"
    await session.flush()
    await failure(session)


async def _bug(_session) -> None:
    raise RuntimeError("a bug in the rule")


async def _bad_query(session) -> None:
    await session.execute(text("SELECT * FROM a_table_that_does_not_exist"))  # the database refuses it, which poisons a transaction with no savepoint


@pytest.mark.parametrize("failure", [_bug, _bad_query])
async def test_a_rule_that_raises_is_logged_undone_and_does_not_stop_the_sending(db_session, monkeypatch, caplog, failure):
    _rep, _account, _sequence, _people, rows, _deal = await _scene(db_session)
    await tool.switch(db_session, True)
    ids = [rows[name].id for name in ("Dana", "Mo")]  # read now: undoing the rule's work expires what the session had loaded

    async def broken(session, _now):
        await _half_done_then(session, failure)

    monkeypatch.setattr(rule, "run", broken)

    with caplog.at_level(logging.ERROR, logger=sequence_runner.__name__):
        assert await sequence_runner._deal_stage_rule(db_session) is None

    assert "The demo and Qualified lead rule failed this minute" in caplog.text
    # What it had half done is gone, and the same session carries on to what the job does next: claiming what is due to send.
    statuses = dict((await db_session.execute(select(EnrollmentRecord.id, EnrollmentRecord.status).where(EnrollmentRecord.id.in_(ids)))).all())
    assert [statuses[one] for one in ids] == ["active", "active"]
    assert isinstance(await sending.claim_due(db_session), list)
    await db_session.commit()


async def test_a_rule_that_works_is_run_as_before_and_its_work_is_kept(db_session):
    _rep, _account, _sequence, _people, rows, _deal = await _scene(db_session)
    await tool.switch(db_session, True)

    assert await sequence_runner._deal_stage_rule(db_session) == {"paused": 1, "ended": 0, "asked": 0}
    await db_session.commit()

    assert [(await _fresh(db_session, rows[name])).status for name in ("Dana", "Mo")] == ["paused", "active"]
    # Off, it is one settings read and nothing else.
    await tool.switch(db_session, False)
    assert await sequence_runner._deal_stage_rule(db_session) == {"paused": 0, "ended": 0, "asked": 0}
    assert now() is not None
