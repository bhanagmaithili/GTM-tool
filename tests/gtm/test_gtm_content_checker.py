"""The pipeline Checker's verdict kept on the piece: an answer with a check stores check_verdict / check_issues / check_at, an answer without one changes nothing, a later answer replaces the earlier,
a verdict that is not pass, flag or fail is kept raw with no verdict, and it only shows: nothing here blocks an approval. Studio is never called."""
from __future__ import annotations

import json
import uuid
from datetime import datetime

import pytest
from sqlalchemy import select

from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.content_sequences import checker
from gtm.modules.sourcing import results
from gtm.platform import workspace
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.sourcing_helpers import NOW
from tests.gtm.test_gtm_content_pipeline_callback import ANSWER, _queued
from tests.gtm.test_gtm_content_sequence_agent import _the_run

ISSUES = [{"rule": "Unsupported claim", "excerpt": "cuts onboarding by 90%", "severity": "high"}, {"rule": "Tone", "excerpt": "", "severity": "low"}]


async def _answer(db_session, studio, **changes):
    answer = {**ANSWER, "crm_run_id": str(studio.id), **changes}
    for key in [k for k, v in changes.items() if v is None]:
        answer.pop(key)
    body = {"workflow": "marketing.content.pipeline", "crm_run_id": str(studio.id), "status": "succeeded", "output": json.dumps(answer), "error": ""}
    assert (await results.receive(db_session, body, NOW))["ok"] is True


async def _piece(api, mine, sid, theirs):
    run = await _the_run(api, mine, sid)
    return (await api.get(f"/api/v2/content-pieces/{run['piece_id']}", headers=theirs)).json()


async def test_an_answer_with_a_check_stores_the_verdict_the_issues_and_when(api, db_session):
    sid, mine, theirs, run, studio = await _queued(api, db_session)
    await _answer(db_session, studio, check={"verdict": "FAIL", "issues": ISSUES})
    piece = await _piece(api, mine, sid, theirs)
    assert piece["check_verdict"] == "fail" and piece["check_at"]
    assert piece["check_issues"] == [{"rule": "Unsupported claim", "excerpt": "cuts onboarding by 90%", "severity": "high"}, {"rule": "Tone", "excerpt": "", "severity": "low"}]
    assert piece["status"] == "in_review" and piece["can_review"] is True  # it only shows: the approver can still approve
    listed = (await api.get("/api/v2/content-pieces", headers=theirs, params={"scope": "approving"})).json()
    assert any(p["id"] == piece["id"] and p["check_verdict"] == "fail" for p in (listed if isinstance(listed, list) else listed.get("items", [])))


async def test_an_answer_without_a_check_leaves_the_fields_empty_and_the_draft_unchanged(api, db_session):
    sid, mine, theirs, run, studio = await _queued(api, db_session)
    await _answer(db_session, studio, check=None)
    piece = await _piece(api, mine, sid, theirs)
    assert (piece["check_verdict"], piece["check_issues"], piece["check_at"]) == (None, [], None)
    assert piece["status"] == "in_review" and piece["title"] == "Encore: 6 weeks"


async def test_a_verdict_that_is_not_pass_flag_or_fail_is_kept_raw_and_the_verdict_stays_empty(api, db_session):
    sid, mine, theirs, run, studio = await _queued(api, db_session)
    await _answer(db_session, studio, check={"verdict": "looks fine to me", "issues": []})
    piece = await _piece(api, mine, sid, theirs)
    assert piece["check_verdict"] is None and piece["check_at"]
    row = (await db_session.scalars(select(ContentPieceRecord).where(ContentPieceRecord.id == uuid.UUID(piece["id"])))).one()
    assert row.check_raw["verdict"] == "looks fine to me"


def test_a_later_answer_replaces_the_earlier_and_an_empty_one_changes_nothing():
    piece = ContentPieceRecord(id=uuid.uuid4(), kind="post", title="t", body="b")
    checker.apply(piece, checker.parse({"check": {"verdict": "fail", "issues": ISSUES}}), datetime(2026, 11, 17, 1))
    assert (piece.check_verdict, len(piece.check_issues)) == ("fail", 2)
    checker.apply(piece, checker.parse({"draft": {"body": "x"}}), datetime(2026, 11, 17, 2))  # no check in this answer
    assert (piece.check_verdict, piece.check_at) == ("fail", datetime(2026, 11, 17, 1))
    checker.apply(piece, checker.parse({"check": {"verdict": "pass", "issues": []}}), datetime(2026, 11, 17, 3))
    assert (piece.check_verdict, piece.check_issues, piece.check_at) == ("pass", [], datetime(2026, 11, 17, 3))


@pytest.mark.parametrize("part, verdict, count", [
    ('{"verdict": "flag", "issues": ["too long"]}', "flag", 1),  # the check as JSON text, an issue as a plain string
    ({"verdict": "pass"}, "pass", 0),
    ("all good", None, 0),  # plain text: kept raw, no verdict
    ({"verdict": "flag", "issues": [{"code": "C2", "quote": "q"}, 7, None, {}]}, "flag", 1),  # other key names tolerated, junk dropped
])
def test_the_check_is_read_tolerantly(part, verdict, count):
    parsed = checker.parse({"check": part})
    assert parsed is not None and parsed["verdict"] == verdict and len(parsed["issues"]) == count


def test_a_huge_answer_is_cut_to_a_small_raw_copy_and_the_issues_are_capped():
    parsed = checker.parse({"check": {"verdict": "flag", "issues": [{"rule": f"r{i}"} for i in range(200)], "notes": "x" * 50000}})
    assert len(parsed["issues"]) == checker.MAX_ISSUES and len(parsed["raw"]["text"]) <= checker.RAW_LIMIT


async def test_nobody_outside_marketing_reads_a_piece_with_a_check_in_any_workspace(api, db_session):
    sid, mine, theirs, run, studio = await _queued(api, db_session)
    await _answer(db_session, studio, check={"verdict": "fail", "issues": ISSUES})
    piece = await _piece(api, mine, sid, theirs)
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in (bearer(token_for(user, role)), {**bearer(token_for(user, role)), workspace.HEADER: "marketing"}, {**bearer(token_for(user, role)), workspace.HEADER: "partner"}):
            assert (await api.get(f"/api/v2/content-pieces/{piece['id']}", headers=headers)).status_code == 403
            assert (await api.get("/api/v2/content-pieces", headers=headers)).status_code == 403
