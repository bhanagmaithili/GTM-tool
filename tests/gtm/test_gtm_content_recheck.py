"""Re-check: a person asks the Checker to read an edited draft again, and once more automatically when an edited draft is sent for review. One paid Studio run on the text as it is now, never while one is running, never twice for the same text,
never when the Studio slot is off; the verdict lands on the piece and in History and blocks nothing. Studio is never called: runs are only queued and finished by hand."""
from __future__ import annotations

import json
import uuid

from sqlalchemy import select

from gtm.modules.content.models import ContentPieceEventRecord, ContentPieceRecord
from gtm.modules.content_sequences import agent, recheck
from gtm.modules.sourcing import results
from gtm.modules.sourcing.models import StudioRunRecord
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.sourcing_helpers import NOW
from tests.gtm.test_gtm_content_checker import ISSUES, _answer, _piece
from tests.gtm.test_gtm_content_pipeline_callback import ANSWER, _queued
from tests.gtm.test_gtm_content_sequence_agent import MARKETING, _marketer, _slots

PIECES = "/api/v2/content-pieces"


async def _row(db_session, pid):
    return (await db_session.scalars(select(ContentPieceRecord).where(ContentPieceRecord.id == uuid.UUID(pid)))).one()


async def _rechecks(db_session):
    return [r for r in (await db_session.scalars(select(StudioRunRecord))).all() if (r.request or {}).get("stage") == "recheck"]


async def _edited(api, db_session, verdict="fail"):
    sid, mine, theirs, run, studio = await _queued(api, db_session)
    await _answer(db_session, studio, check={"verdict": verdict, "issues": ISSUES})
    piece = await _piece(api, mine, sid, theirs)
    row = await _row(db_session, piece["id"])
    row.body = "A new, edited text that the Checker has not read."
    await db_session.flush()
    return mine, theirs, piece["id"], row


async def _detail(api, headers, pid):
    return (await api.get(f"{PIECES}/{pid}", headers=headers)).json()


async def test_an_edit_makes_the_check_stale_and_recheck_asks_studio_once_for_the_text_as_it_is_now(api, db_session):
    sid, mine, theirs, run, studio = await _queued(api, db_session)
    await _answer(db_session, studio, check={"verdict": "fail", "issues": ISSUES})
    piece = await _piece(api, mine, sid, theirs)
    assert (piece["check_stale"], piece["can_recheck"], piece["recheck_note"]) == (False, False, recheck.SAME)  # nothing changed since the check: no second run for the same text
    row = await _row(db_session, piece["id"])
    row.body = "A new, edited text."
    await db_session.flush()
    stale = await _detail(api, mine, piece["id"])
    assert (stale["check_stale"], stale["can_recheck"], stale["rechecking"]) == (True, True, False)
    assert (await api.post(f"{PIECES}/{piece['id']}/recheck", headers=mine)).status_code == 200
    queued = await _rechecks(db_session)
    assert len(queued) == 1 and queued[0].request["why"] == "after_edit"
    sent = await agent.build(db_session, queued[0], NOW)
    assert sent["stage"] == "recheck" and tuple(sent["piece"]) == recheck.PIECE_KEYS and sent["piece"]["body"] == "A new, edited text."
    assert "approved_facts" in sent and "request" in sent  # the same brief, facts and sources the Checker step gets
    assert sent["brief"] == {"title": "B"} and "brief" not in sent["request"]  # the draft's brief goes TOP-LEVEL, where Studio's recheck step reads it, never inside request
    running = await _detail(api, mine, piece["id"])
    assert running["rechecking"] is True and running["can_recheck"] is False and running["recheck_note"] == recheck.RUNNING
    assert (await api.post(f"{PIECES}/{piece['id']}/recheck", headers=mine)).status_code == 409  # a second press makes no second paid run
    assert len(await _rechecks(db_session)) == 1


async def test_the_new_verdict_lands_on_the_piece_and_in_history_and_the_same_text_is_never_checked_twice(api, db_session):
    mine, theirs, pid, row = await _edited(api, db_session)
    assert (await api.post(f"{PIECES}/{pid}/recheck", headers=mine)).status_code == 200
    studio = (await _rechecks(db_session))[0]
    body = {"workflow": "marketing.content.pipeline", "crm_run_id": str(studio.id), "status": "succeeded", "output": json.dumps({**ANSWER, "crm_run_id": str(studio.id), "check": {"verdict": "pass"}}), "error": ""}
    assert (await results.receive(db_session, body, NOW)) == {"ok": True}
    landed = await _detail(api, mine, pid)
    assert (landed["check_verdict"], landed["check_stale"], landed["rechecking"]) == ("pass", False, False)
    assert any(e["body"] and e["body"].startswith("Re-checked after an edit") for e in landed["events"])
    again = await api.post(f"{PIECES}/{pid}/recheck", headers=mine)
    assert again.status_code == 409 and recheck.SAME in again.text and len(await _rechecks(db_session)) == 1


async def test_a_failed_recheck_keeps_the_earlier_check_and_says_the_checker_is_not_ready_in_history(api, db_session):
    mine, theirs, pid, row = await _edited(api, db_session)
    await api.post(f"{PIECES}/{pid}/recheck", headers=mine)
    studio = (await _rechecks(db_session))[0]
    body = {"workflow": "marketing.content.pipeline", "crm_run_id": str(studio.id), "status": "failed", "output": "", "error": "Studio timed out"}
    await results.receive(db_session, body, NOW)
    after = await _detail(api, mine, pid)
    assert after["check_verdict"] == "fail" and after["check_stale"] is True  # the old verdict still shows, flagged as edited since
    assert any("Studio timed out" in e["body"] and "did not finish" in e["body"] and "earlier check is still shown" in e["body"] for e in after["events"])  # the real reason (was: "not ready")


async def test_with_the_studio_slot_off_nothing_is_asked_and_the_panel_says_so(api, db_session):
    mine, theirs, pid, row = await _edited(api, db_session)
    await _slots(db_session, ready=False)
    note = await _detail(api, mine, pid)
    assert (note["can_recheck"], note["recheck_note"]) == (False, recheck.OFF)
    refused = await api.post(f"{PIECES}/{pid}/recheck", headers=mine)
    assert refused.status_code == 409 and recheck.OFF in refused.text and await _rechecks(db_session) == []


async def test_sending_an_edited_draft_for_review_re_checks_it_once_and_never_blocks_the_send(api, db_session):
    mine, theirs, pid, row = await _edited(api, db_session)
    await recheck.before_review(db_session, row, NOW)
    await recheck.before_review(db_session, row, NOW)  # a second send, or a retry: one run already queued
    queued = await _rechecks(db_session)
    assert len(queued) == 1 and queued[0].request["why"] == "before_review"
    studio = queued[0]
    body = {"workflow": "marketing.content.pipeline", "crm_run_id": str(studio.id), "status": "succeeded", "output": json.dumps({**ANSWER, "crm_run_id": str(studio.id), "check": {"verdict": "flag", "issues": ISSUES}}), "error": ""}
    await results.receive(db_session, body, NOW)
    await recheck.before_review(db_session, row, NOW)  # same text, already checked: nothing more
    assert len(await _rechecks(db_session)) == 1
    events = (await db_session.scalars(select(ContentPieceEventRecord).where(ContentPieceEventRecord.piece_id == row.id))).all()
    assert any((e.body or "").startswith("Re-checked before review") for e in events)


async def test_an_unedited_draft_is_not_re_checked_before_review_and_a_switched_off_checker_is_said_in_history(api, db_session):
    sid, mine, theirs, run, studio = await _queued(api, db_session)
    await _answer(db_session, studio, check={"verdict": "pass"})
    row = await _row(db_session, (await _piece(api, mine, sid, theirs))["id"])
    await recheck.before_review(db_session, row, NOW)
    assert await _rechecks(db_session) == []  # not edited since the check
    row.body = "Edited."
    await _slots(db_session, ready=False)
    await recheck.before_review(db_session, row, NOW)
    assert await _rechecks(db_session) == []
    events = (await db_session.scalars(select(ContentPieceEventRecord).where(ContentPieceEventRecord.piece_id == row.id))).all()
    assert any(e.body == f"Not re-checked before review: {recheck.OFF}" for e in events)  # the refusal, said on the piece


async def test_an_older_check_without_a_fingerprint_is_never_called_stale():
    piece = ContentPieceRecord(id=uuid.uuid4(), kind="post", title="t", body="b", check_verdict="pass", check_raw={"verdict": "pass"})
    assert recheck.stale(piece) is False


async def test_only_the_author_the_owner_or_an_admin_can_ask_and_other_roles_get_403(api, db_session):
    mine, theirs, pid, row = await _edited(api, db_session)
    _, stranger = await _marketer(db_session)
    assert (await api.post(f"{PIECES}/{pid}/recheck", headers=stranger)).status_code == 403
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for headers in ({**bearer(token_for(user, role)), **MARKETING}, bearer(token_for(user, role))):
            assert (await api.post(f"{PIECES}/{pid}/recheck", headers=headers)).status_code in (401, 403)
    assert await _rechecks(db_session) == []


async def test_a_recheck_that_gets_no_callback_frees_the_lock_after_ten_minutes_says_so_and_a_late_answer_is_still_taken(api, db_session):
    mine, theirs, pid, row = await _edited(api, db_session)
    assert recheck.GIVE_UP.total_seconds() == 600
    assert (await api.post(f"{PIECES}/{pid}/recheck", headers=mine)).status_code == 200
    first = (await _rechecks(db_session))[0]
    assert await recheck.running(db_session, row, first.queued_at) is True
    first.queued_at = first.queued_at - recheck.GIVE_UP - recheck.GIVE_UP.__class__(minutes=1)  # ten minutes pass with no callback (Studio ends the run before it posts)
    await db_session.flush()
    lapsed = await _detail(api, mine, pid)
    assert (lapsed["rechecking"], lapsed["can_recheck"], lapsed["recheck_note"]) == (False, True, recheck.TIMED_OUT)  # the panel stops saying 'checking', the lock is free, no second run started by itself
    assert len(await _rechecks(db_session)) == 1
    assert (await api.post(f"{PIECES}/{pid}/recheck", headers=mine)).status_code == 200  # a person tries again: one new paid run
    assert len(await _rechecks(db_session)) == 2
    again = await _detail(api, mine, pid)
    assert sum(1 for e in again["events"] if (e["body"] or "").startswith("Re-check: the check did not answer")) == 1  # said once in History
    body = {"workflow": "marketing.content.pipeline", "crm_run_id": str(first.id), "status": "succeeded", "output": json.dumps({**ANSWER, "crm_run_id": str(first.id), "check": {"verdict": "pass"}}), "error": ""}
    await results.receive(db_session, body, NOW)  # the late answer to the first run is still taken in
    late = await _detail(api, mine, pid)
    assert late["check_verdict"] == "pass" and any((e["body"] or "").startswith("Re-checked after an edit") for e in late["events"])


def test_the_live_checkers_pass_with_warnings_is_a_flag():
    from gtm.modules.content_sequences import checker

    checked = checker.parse({"check": {"verdict": "pass_with_warnings", "checks": [{"id": "C4", "result": "warn", "flags": [{"issue": "Passive phrasing", "evidence": "was done", "fix": "Say who did it", "location": "body"}]}]}})
    assert checked is not None and checked["verdict"] == "flag" and checked["issues"][0]["rule"] == "Passive phrasing"
