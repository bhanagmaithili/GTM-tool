"""A run's health issues as Studio reports them: one odd value must never fail Settings → Agents & Workflows (3 Nov 2026,
when partner.research reported ``recovered: 2`` and the page's GET /api/v2/sourcing/settings returned 500)."""
from __future__ import annotations

import uuid

from gtm.modules.sourcing.models import StudioRunRecord
from gtm.modules.sourcing.queue import run_view
from gtm.platform.types import utc_now_naive


def _run(*issues: object) -> StudioRunRecord:
    return StudioRunRecord(
        id=uuid.uuid4(), job_slot="partner.research", status="succeeded", is_test=False, queued_at=utc_now_naive(), counts={}, skipped=[],
        health={"ok": False, "issues": list(issues)},
    )  # fmt: skip


def test_recovered_is_a_count_so_any_number_above_zero_means_it_recovered():
    view = run_view(_run({"step": "research", "recovered": 2}, {"step": "fetch", "recovered": 0}, {"step": "score", "recovered": True}), {})
    assert [issue.recovered for issue in view.issues] == [True, False, True]


def test_a_value_of_the_wrong_kind_reads_as_not_given_and_the_rest_of_the_issue_stays():
    view = run_view(_run({"round": "x", "step": "research", "recovered": "yes", "error": "Timed out", "tool": 7}, "not an issue"), {})
    [issue] = view.issues
    assert issue.round is None and issue.recovered is None
    assert issue.step == "research" and issue.error == "Timed out" and issue.tool == "7"


def test_a_round_is_kept_when_it_is_a_whole_number():
    view = run_view(_run({"round": 3, "recovered": 1}, {"round": True}), {})
    assert [(issue.round, issue.recovered) for issue in view.issues] == [(3, True), (None, None)]
