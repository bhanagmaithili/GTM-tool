"""The AI answers run gate is hand B's own monitor gate (audits_in_ai_answers.dry_run): the preview and the real run read the same function, and each refusal reaches the person in the exact screen-6 words (409 detail on Run now, banner on the screen). The monitor's reads are stood in (no BeaconTrack call, no Studio call, nothing spent)."""
from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import select

from gtm.modules.marketing_organic import refusals, run_gate
from gtm.modules.marketing_plan import audits_in_ai_answers as monitor
from gtm.modules.marketing_plan import audits_run
from gtm.modules.marketing_plan.audit_models import AuditRunRecord
from gtm.modules.tool_sync.models import ToolConnection
from gtm.platform.types import utc_now_naive
from tests.gtm.test_gtm_marketing_organic_reads import _world as _plan_world
from tests.gtm.test_gtm_marketing_organic_reads import URL
from tests.gtm.test_gtm_marketing_organic_writes import _marketer

WORDS = {  # the approved mock, screen 6 (States.dc.html), AI answers table
    "not_connected": "Monitor not run: BeaconTrack is not connected. Nothing was sent and nothing was spent.",
    "no_answers": "Monitor not run: BeaconTrack returned no answers for the week of 9 Nov. Nothing was spent.",
    "no_competitors": "Gaps cannot be found: no competitors are set. Add them under AI-answers tracking.",
    "empty": "Needs input: the answer list was empty. The preflight shows what was sent. No paid run was made.",
}


def test_the_stand_in_words_are_the_mocks_and_hand_bs_own():
    assert monitor.NOT_CONNECTED == WORDS["not_connected"] and monitor.NO_COMPETITORS == WORDS["no_competitors"] and monitor.EMPTY_LIST == WORDS["empty"]
    assert monitor.no_answers(date(2026, 11, 9)) == WORDS["no_answers"] and refusals.no_answers(date(2026, 11, 9)) == WORDS["no_answers"]


async def _ready(session, monkeypatch, said):
    """A CEO, audits on, the AI answers audit on; the monitor's input step answers ``said`` as its refusal (None = it may go)."""
    _, ceo = await _marketer(session, role="ceo")
    ai, _, ai_audit, *_ = await _plan_world(session, setup={"sections": {"AI-answers tracking": {"competitors": "Whatfix"}}})
    await audits_run.set_enabled(session, True)
    ai_audit.enabled = True
    await session.flush()

    async def plan(session, today=None):  # the monitor's one gate is plan() since hand B's contract rework (prepare() only reads it)
        return (None if said is not None else monitor.Plan({"run_date": "2026-11-09"}, [{"question_id": "q1", "question": "q", "engine": "ChatGPT", "answer_text": "a", "cited_urls": [], "previous": None}], 1, 1, [])), said, []

    monkeypatch.setattr(monitor, "plan", plan)
    return ceo, ai_audit


@pytest.mark.parametrize("word", list(WORDS))
async def test_each_monitor_refusal_comes_through_the_409_detail_in_the_exact_words_and_the_preview_says_the_same(api, db_session, monkeypatch, word):
    ceo, _ = await _ready(db_session, monkeypatch, WORDS[word])
    refused = await api.post(f"{URL}/ai-answers/run", headers=ceo)
    assert refused.status_code == 409 and refused.json()["detail"] == WORDS[word]
    assert await run_gate.dry_run(db_session, "ai") == {"would_run": False, "refusal": WORDS[word]}  # one gate: the preview reads it too
    assert (await db_session.scalars(select(AuditRunRecord))).all() == []  # nothing was started


async def test_a_monitor_that_may_go_is_not_refused_by_the_gate(api, db_session, monkeypatch):
    await _ready(db_session, monkeypatch, None)
    assert await run_gate.refusal(db_session, "ai") is None and await run_gate.dry_run(db_session, "ai") == {"would_run": True, "refusal": None}


async def test_the_run_gate_calls_the_monitors_dry_run_not_a_second_gate_of_its_own(api, db_session, monkeypatch):
    ceo, _ = await _ready(db_session, monkeypatch, None)
    calls = []

    async def dry_run(session, today=None):
        calls.append(1)
        return {"refusal": "SENTINEL from the monitor"}

    monkeypatch.setattr(monitor, "dry_run", dry_run)
    assert (await api.post(f"{URL}/ai-answers/run", headers=ceo)).json()["detail"] == "SENTINEL from the monitor"
    assert (await run_gate.dry_run(db_session, "ai"))["refusal"] == "SENTINEL from the monitor" and len(calls) == 2


@pytest.mark.parametrize(("word", "kind"), [("not_connected", "bad"), ("no_answers", "bad"), ("no_competitors", "warn"), ("empty", "bad")])
async def test_a_run_the_monitor_refused_shows_its_words_on_the_screen_banner(api, db_session, word, kind):
    _, mine = await _marketer(db_session)
    _, _, audit, *_ = await _plan_world(db_session, setup={"sections": {"AI-answers tracking": {"competitors": "Whatfix"}}})
    now = utc_now_naive()
    db_session.add(AuditRunRecord(audit_id=audit.id, status="succeeded", started_at=now, ended_at=now, summary=WORDS[word], found=0))  # what audits_run saves when the monitor refuses
    await db_session.flush()
    out = (await api.get(f"{URL}/ai-answers", headers=mine)).json()
    expected = WORDS[word]
    assert out["banner"]["text"] == expected and out["banner"]["kind"] == kind
    assert out["runs"][0]["message"] == expected


async def test_no_answers_for_the_week_shows_when_beacontrack_is_on_but_no_week_was_ever_read(api, db_session):
    _, mine = await _marketer(db_session)
    _, _, audit, *_ = await _plan_world(db_session, setup={"sections": {"AI-answers tracking": {"competitors": "Whatfix"}}})
    bt = await db_session.get(ToolConnection, "beacontrack")
    bt.last_period = date(2026, 11, 9)
    now = utc_now_naive()
    db_session.add(AuditRunRecord(audit_id=audit.id, status="succeeded", started_at=now, ended_at=now, summary="Studio answered with nothing to report", found=0))
    await db_session.flush()
    out = (await api.get(f"{URL}/ai-answers", headers=mine)).json()
    assert out["week_of"] is None and out["banner"] == {"kind": "warn", "text": WORDS["no_answers"]}


async def test_run_now_with_the_audits_own_switch_off_is_refused_with_the_same_words_as_the_banner(api, db_session, monkeypatch):
    ceo, ai_audit = await _ready(db_session, monkeypatch, None)
    ai_audit.enabled = False
    await db_session.flush()
    refused = await api.post(f"{URL}/ai-answers/run", headers=ceo)
    assert refused.status_code == 409 and refused.json()["detail"] == refusals.OWN_OFF_MONITOR
    assert (await api.get(f"{URL}/ai-answers", headers=ceo)).json()["banner"]["text"] == refused.json()["detail"]
