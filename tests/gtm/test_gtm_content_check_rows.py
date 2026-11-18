"""The Checker's answer one check at a time for Review and send's plain-words panel: one row per check with its id, name and result (passes included), the flags under each, the rows kept when a big
answer is cut short, the History line that no longer carries the raw JSON, and nothing here blocks an approval. Studio is never called."""
from __future__ import annotations

import json
import uuid
from datetime import date, datetime

from sqlalchemy import select

from gtm.modules.content import check_rows
from gtm.modules.content.models import ContentPieceEventRecord
from gtm.modules.content_sequences import agent, checker, runner
from gtm.modules.sourcing.models import StudioRunRecord
from tests.gtm.test_gtm_content_sequence_agent import BASE, _on, _setup, _slots, _the_run

PILLAR_CHECK = {
    "status": "ok", "verdict": "fail", "blocking_count": 2, "summary_for_approver": "Two things to fix before this goes out.", "asset_id": "a1", "placeholders": [],
    "checks": [
        {"id": "C4", "name": "Voice", "result": "warn", "flags": [{"issue": "Passive phrasing", "fix": "Use the active voice", "evidence": "was reduced by the team", "location": "Section 2"}]},
        {"id": "C5", "name": "Sourcing", "result": "fail", "flags": [{"issue": 'Uses "only" without a source', "fix": "Add a source or drop the word", "evidence": "only 6 weeks", "location": "Intro"}]},
        {"id": "C7", "name": "Internal links", "result": "fail", "flags": [{"issue": "No internal links; at least two required", "fix": "Link two live pages", "evidence": "", "location": "Body"}]},
        {"id": "C1", "name": "Headline", "result": "pass", "flags": []},
    ],
}


def test_the_real_pillar_shape_gives_one_row_per_check_with_passes_and_flags():
    rows = check_rows.rows(PILLAR_CHECK["checks"])
    assert [(r["id"], r["name"], r["result"], len(r["flags"])) for r in rows] == [("C4", "Voice", "warn", 1), ("C5", "Sourcing", "fail", 1), ("C7", "Internal links", "fail", 1), ("C1", "Headline", "pass", 0)]
    assert rows[1]["flags"][0] == {"issue": 'Uses "only" without a source', "fix": "Add a source or drop the word", "evidence": "only 6 weeks", "location": "Intro"}


def test_rows_are_read_tolerantly_and_junk_is_dropped():
    rows = check_rows.rows([{"id": "C2", "result": "FAIL", "flags": ["Too long", {}, 7]}, "junk", None, {"check_id": "C3", "title": "Tone", "status": "maybe"}])
    assert [(r["id"], r["name"], r["result"]) for r in rows] == [("C2", "", "fail"), ("C3", "Tone", "")]
    assert rows[0]["flags"] == [{"issue": "Too long", "fix": "", "evidence": "", "location": ""}]
    assert check_rows.rows(None) == [] and check_rows.rows_of("text") == [] and check_rows.rows_of({}) == []


def test_a_cut_answer_still_keeps_its_rows_and_the_approver_summary():
    big = {**PILLAR_CHECK, "notes": "x" * 50000}
    parsed = checker.parse({"check": big})
    assert len(parsed["raw"]["text"]) <= checker.RAW_LIMIT and parsed["raw"]["summary_for_approver"] == PILLAR_CHECK["summary_for_approver"]
    assert [r["id"] for r in check_rows.rows_of(parsed["raw"])] == ["C4", "C5", "C7", "C1"]
    small = checker.parse({"check": PILLAR_CHECK})
    assert [r["id"] for r in check_rows.rows_of(small["raw"])] == ["C4", "C5", "C7", "C1"]  # a small answer keeps its checks as sent


def test_the_history_line_is_short_and_plain():
    assert checker.short_line({"check": PILLAR_CHECK}) == "The Checker said fail: 3 to look at."
    assert checker.short_line({"check": {"verdict": "pass"}}) == "The Checker said pass."
    assert checker.short_line({"check": "all good"}) == "The Checker answered without a pass, flag or fail."
    assert checker.short_line({"draft": {"body": "x"}}) == ""


async def test_the_piece_carries_the_rows_and_the_history_comment_drops_the_raw_json(api, db_session):
    sid, _, mine, theirs, admin = await _setup(api, db_session)
    await _slots(db_session)
    await _on(api, admin)
    await runner.sweep(db_session, date(2026, 11, 18))
    run = await _the_run(api, mine, sid)
    await api.patch(f"{BASE}/runs/{run['id']}", headers=mine, json={"theme": "Encore recap"})
    await runner.sweep(db_session, date(2026, 11, 18))
    queued = (await db_session.scalars(select(StudioRunRecord))).one()
    out = json.dumps({"status": "succeeded", "draft": {"title": "Encore", "body": "We cut onboarding from 14 to only 6 weeks."}, "check": PILLAR_CHECK})
    await agent.finish(db_session, queued, status="succeeded", output=out, error=None, now=datetime(2026, 11, 18, 9))
    run = await _the_run(api, mine, sid)
    piece = (await api.get(f"/api/v2/content-pieces/{run['piece_id']}", headers=theirs)).json()
    assert piece["check_verdict"] == "fail" and piece["check_summary"] == "Two things to fix before this goes out."
    assert [(r["id"], r["name"], r["result"]) for r in piece["check_rows"]] == [("C4", "Voice", "warn"), ("C5", "Sourcing", "fail"), ("C7", "Internal links", "fail"), ("C1", "Headline", "pass")]
    assert piece["status"] == "in_review" and piece["can_review"] is True  # display only: the approver can still approve
    events = (await db_session.scalars(select(ContentPieceEventRecord.body).where(ContentPieceEventRecord.piece_id == uuid.UUID(piece["id"])))).all()
    said = next(e for e in events if "Drafted by" in (e or ""))
    assert "The Checker said fail: 3 to look at." in said and '"checks"' not in said and "blocking_count" not in said


def test_a_c11_guidelines_warn_and_a_c4_hedging_flag_are_rows_like_any_other_with_no_list_of_known_ids():
    checks = [
        {"id": "C4", "name": "Voice", "result": "warn", "flags": [{"issue": "Hedging: might, could possibly", "fix": "State it plainly", "evidence": "could possibly help", "location": "Section 1"}]},
        {"id": "C11", "name": "Guidelines", "result": "warn", "flags": [{"issue": "Breaks the channel guideline: no exclamation marks", "fix": "Remove it", "evidence": "Ship faster!", "location": "Intro"}]},
        {"id": "C99", "name": "Brand new check", "result": "fail", "flags": [{"issue": "Something new"}]},
    ]
    parsed = checker.parse({"check": {"verdict": "flag", "summary_for_approver": "Two warnings.", "checks": checks}})
    assert [(r["id"], r["name"], r["result"], len(r["flags"])) for r in check_rows.rows_of(parsed["raw"])] == [("C4", "Voice", "warn", 1), ("C11", "Guidelines", "warn", 1), ("C99", "Brand new check", "fail", 1)]
    assert [(i["rule"], i["severity"], i["excerpt"], i.get("location")) for i in parsed["issues"]][1] == ("Breaks the channel guideline: no exclamation marks", "warn", "Ship faster!", "Intro")
