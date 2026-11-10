"""The Exa searches a research run may make: the motion's limit, what a run is sent, and the note when a run goes over (Rakesh, 10 Nov)."""
from __future__ import annotations

from datetime import timedelta

import pytest

from gtm.modules.sourcing import exa_cap, runs
from gtm.modules.sourcing import settings as sourcing_settings
from gtm.modules.sourcing.schemas import MotionChange
from gtm.modules.sourcing.vocabulary import DEFAULT_MOTION, TEST_RUN_EXA_SEARCHES
from tests.gtm.factories import make_user
from tests.gtm.sourcing_helpers import NOW, FakeStudio, output, run_through

pytestmark = pytest.mark.asyncio


@pytest.fixture
def studio() -> FakeStudio:
    return FakeStudio()


async def test_a_real_run_is_sent_the_motions_limit_and_a_test_run_the_smaller_of_it_and_thirty(db_session, studio):
    assert DEFAULT_MOTION["exa_searches_per_run"] == 120 and TEST_RUN_EXA_SEARCHES == 30
    real = await run_through(db_session, studio, "M1")
    assert studio.started[0][1]["limits"] == {"exa_searches_per_run": 120} and real.counts["exa_searches_cap"] == 120
    await runs.finish(db_session, real, status="failed", output=None, error="x", now=NOW)

    test = await run_through(db_session, studio, "M1", mock_run=True)
    assert studio.started[1][1]["limits"] == {"exa_searches_per_run": 30} and test.counts["exa_searches_cap"] == 30
    await runs.finish(db_session, test, status="failed", output=None, error="x", now=NOW)

    admin = await make_user(db_session, role="admin")
    await sourcing_settings.save_motion(db_session, admin, "M1", MotionChange(exa_searches_per_run=200))
    big = await run_through(db_session, studio, "M1")
    assert studio.started[2][1]["limits"] == {"exa_searches_per_run": 200} and big.counts["exa_searches_cap"] == 200
    await runs.finish(db_session, big, status="failed", output=None, error="x", now=NOW)
    await sourcing_settings.save_motion(db_session, admin, "M1", MotionChange(exa_searches_per_run=10))
    low_test = await run_through(db_session, studio, "M1", mock_run=True)
    assert studio.started[3][1]["limits"] == {"exa_searches_per_run": 10} and low_test.counts["exa_searches_cap"] == 10
    await runs.finish(db_session, low_test, status="failed", output=None, error="x", now=NOW)
    # Another motion keeps its own.
    other = await sourcing_settings.load(db_session)
    assert sourcing_settings.motion_of(other, "M2")["exa_searches_per_run"] == 120


async def test_the_limit_is_a_whole_number_from_one_to_five_thousand():
    for bad in (0, -5, 5001):
        with pytest.raises(ValueError):
            MotionChange(exa_searches_per_run=bad)
    assert MotionChange(exa_searches_per_run=1).exa_searches_per_run == 1 and MotionChange().exa_searches_per_run is None


async def test_a_run_that_reports_more_searches_than_its_limit_gets_a_note_in_the_run_log_and_nothing_else_changes(db_session, studio):
    run = await run_through(db_session, studio, "M1")
    studio.finish(run.execution_id, output([], health={"ok": True, "issues": [{"step": "1a", "type": "timeout", "error": "slow"}], "shortfall": None}, usage={"exa_searches": 150, "moltsets_records": 3}))
    await runs.tick(db_session, studio, NOW + timedelta(minutes=10))
    await db_session.refresh(run)
    assert run.status == "succeeded" and run.counts["exa_searches_over_cap"] == 150
    issues = run.health["issues"]
    assert [issue["type"] for issue in issues] == ["timeout", "exa_over_cap"] and "150 Exa searches" in issues[1]["error"] and "limit of 120" in issues[1]["error"]
    assert run.health["ok"] is True  # no action is taken: the run is as Studio left it


async def test_no_note_at_or_under_the_limit_or_without_a_count_and_a_second_look_does_not_repeat_it(db_session, studio):
    run = await run_through(db_session, studio, "M1")
    run.usage = {"exa_searches": 120}
    exa_cap.note_overspend(run)
    assert "exa_searches_over_cap" not in (run.counts or {}) and not (run.health or {}).get("issues")
    run.usage = {"note": "none"}
    exa_cap.note_overspend(run)
    assert not (run.health or {}).get("issues")
    run.usage = {"exa_searches": 121}
    exa_cap.note_overspend(run)
    exa_cap.note_overspend(run)
    assert [issue["type"] for issue in run.health["issues"]] == ["exa_over_cap"]
