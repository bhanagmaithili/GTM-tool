# ruff: noqa: F811
"""Hand C: the AI answers monitor wired into the audit run. The request carries crm_run_id and NEVER run_id; up to 3 calls of 2 items one after another; results are folded and the findings derived ONCE after the last call; a failed call is a failed run with its part named.
Stand-in plan (hand B's real Plan dataclass) and stand-in agent replies shaped like results[]; no BeaconTrack, no Studio, nothing paid."""
from __future__ import annotations

import json
import uuid

from sqlalchemy import select

from gtm.modules.marketing_plan import audits_ai_chain, audits_in_ai_answers as ai, audits_preflight
from gtm.modules.marketing_plan.audit_models import AuditRecord, AuditRunRecord, FindingRecord
from gtm.modules.marketing_plan.models import ChannelRecord
from tests.gtm.test_gtm_marketing_audits import BASE, TOKEN, _plan, studio  # noqa: F401 - the fixture
from tests.gtm.test_gtm_marketing_control import _person


def _items(n):
    return [{"question_id": f"q{i}", "question": f"Best tool {i}?", "engine": "chatgpt", "answer_text": f"Answer {i}", "cited_urls": [f"https://rival{i}.com/x"], "previous": None, "beacon_cited": False, "priority": n - i} for i in range(n)]


def _stand_in_plan(monkeypatch, n):
    built = ai.Plan({"run_date": "2026-11-23", "beacon_domains": ["beacon.li"], "approved_facts": ["Beacon automates implementation work."], "tracked_vendors": ["Acme"]}, _items(n), available=n, candidates=n)

    async def plan(session, today=None):
        return built, None, []

    monkeypatch.setattr(ai, "plan", plan)
    return built


async def _ready(api, db_session, monkeypatch, n):
    owner, ceo = await _person(db_session, "ceo")
    await _plan(db_session, owner)
    await api.post(f"{BASE}/audits/load", headers=ceo)
    await api.put(f"{BASE}/audits/switch", json={"enabled": True}, headers=ceo)
    await api.patch(f"{BASE}/audits/ai_answers", json={"enabled": True}, headers=ceo)
    motion = await db_session.scalar(select(AuditRecord.motion_id).where(AuditRecord.key == "ai_answers"))
    db_session.add(ChannelRecord(motion_id=motion, name="AI answers (AEO)", setup={"sections": {"AI-answers tracking": {"competitors": "Acme (acme.com), Globex (globex.com)"}}}))
    await db_session.commit()
    _stand_in_plan(monkeypatch, n)
    return ceo


def _reply(run_id, results, status="ok", **more):
    body = {"status": status, "results": results, **more}
    return {"requestMetadata": {"metadata": {"crm_run_id": run_id}}, "agent_response": {"result": json.dumps(body)}}


def _result(qid, cited=False, winners=("acme.com",), engine="chatgpt", alert=False, named=("Acme",)):
    return {"question_id": qid, "engine": engine, "beacon_mentioned": False, "beacon_cited": cited, "vendors_named": list(named), "winning_sources": [{"domain": d, "type": "vendor_blog", "url": f"https://{d}/p"} for d in winners], "opportunity": "Publish an answer page.", "alert": alert}


async def test_the_request_carries_crm_run_id_and_never_run_id_and_only_the_monitors_keys(api, db_session, studio, monkeypatch):
    ceo = await _ready(api, db_session, monkeypatch, 2)
    run = (await api.post(f"{BASE}/audits/ai_answers/run", headers=ceo)).json()
    query = studio.calls[0]["query"]
    assert run["status"] == "running" and query["crm_run_id"] == run["id"] and "run_id" not in query  # a run_id key switches the agent to a card-check reply
    assert set(query) == {"crm_run_id", "run_date", "items", "beacon_domains", "approved_facts", "tracked_vendors"} and len(query["items"]) == 2
    assert not {"audit", "mode", "motion", "audit_id", "idempotency_key", "watch", "pages", "callback"} & set(query)  # none of the generic audit keys


async def test_six_items_are_three_calls_of_two_one_after_another_then_the_findings_are_derived_once(api, db_session, studio, monkeypatch):
    ceo = await _ready(api, db_session, monkeypatch, 6)
    first = (await api.post(f"{BASE}/audits/ai_answers/run", headers=ceo)).json()
    assert len(studio.calls) == 1 and [i["question_id"] for i in studio.calls[0]["query"]["items"]] == ["q0", "q1"]
    await api.post(f"{BASE}/audits/callback", json=_reply(first["id"], [_result("q0"), _result("q1", cited=True)]), headers=TOKEN)
    assert len(studio.calls) == 2 and [i["question_id"] for i in studio.calls[1]["query"]["items"]] == ["q2", "q3"]
    second = studio.calls[1]["query"]["crm_run_id"]
    assert second != first["id"] and "run_id" not in studio.calls[1]["query"]
    assert (await db_session.scalar(select(FindingRecord.id))) is None  # nothing is derived after call 1
    await api.post(f"{BASE}/audits/callback", json=_reply(second, [_result("q2"), _result("q3", winners=("unknown.org",), named=())]), headers=TOKEN)
    assert len(studio.calls) == 3 and [i["question_id"] for i in studio.calls[2]["query"]["items"]] == ["q4", "q5"]
    assert (await db_session.scalar(select(FindingRecord.id))) is None  # still nothing: derive once, after the last call
    third = studio.calls[2]["query"]["crm_run_id"]
    await api.post(f"{BASE}/audits/callback", json=_reply(third, [_result("q4"), _result("q5", cited=True)]), headers=TOKEN)
    assert len(studio.calls) == 3  # no fourth call
    gaps = {f.fingerprint: f for f in await db_session.scalars(select(FindingRecord))}
    assert set(gaps) == {ai.fingerprint(q, "chatgpt") for q in ("q0", "q2", "q4")}  # q1 and q5 cited Beacon; q3's winner is no competitor's domain and no competitor is named: not gaps (a named tracked competitor is a gap since hand B's name rule)
    runs = list(await db_session.scalars(select(AuditRunRecord).order_by(AuditRunRecord.started_at)))
    assert [(r.output["part"], r.output["of"], r.status) for r in runs] == [(1, 3, "succeeded"), (2, 3, "succeeded"), (3, 3, "succeeded")]
    assert runs[0].output["summary"].startswith("Part 1 of 3 read") and runs[0].found == 0
    assert runs[-1].output["checked"] and len(runs[-1].output["checked"]) == 6 and runs[-1].found == 3  # all six pairs checked, 3 gaps


async def test_two_items_are_one_call_and_it_derives_at_once(api, db_session, studio, monkeypatch):
    ceo = await _ready(api, db_session, monkeypatch, 2)
    run = (await api.post(f"{BASE}/audits/ai_answers/run", headers=ceo)).json()
    await api.post(f"{BASE}/audits/callback", json=_reply(run["id"], [_result("q0"), _result("q1")]), headers=TOKEN)
    assert len(studio.calls) == 1
    assert len(list(await db_session.scalars(select(FindingRecord)))) == 2


async def test_a_failed_call_is_a_failed_run_naming_its_part_and_the_chain_stops(api, db_session, studio, monkeypatch):
    ceo = await _ready(api, db_session, monkeypatch, 6)
    first = (await api.post(f"{BASE}/audits/ai_answers/run", headers=ceo)).json()
    await api.post(f"{BASE}/audits/callback", json=_reply(first["id"], [_result("q0"), _result("q1")]), headers=TOKEN)
    second = studio.calls[1]["query"]["crm_run_id"]
    await api.post(f"{BASE}/audits/callback", json={"requestMetadata": {"metadata": {"crm_run_id": second}}, "agent_response": {"result": json.dumps({"status": "error", "reason": "The answer list was cut off."})}}, headers=TOKEN)
    failed = await db_session.scalar(select(AuditRunRecord).where(AuditRunRecord.id == uuid.UUID(second)))
    await db_session.refresh(failed)
    assert failed.status == "failed" and failed.error.startswith("Part 2 of 3 failed: ") and "The answer list was cut off." in failed.error
    assert len(studio.calls) == 2 and (await db_session.scalar(select(FindingRecord.id))) is None  # the chain stops: no third call, nothing derived from half the data


async def test_the_preflight_and_the_run_read_the_same_plan_and_a_refusal_comes_back_unchanged(api, db_session, studio, monkeypatch):
    ceo = await _ready(api, db_session, monkeypatch, 5)
    preview = await audits_preflight.dry_run(db_session, "ai_answers")
    assert preview["would_run"] is True and preview["calls"] == 3 and set(preview["keys"]) == {"run_date", "items", "beacon_domains", "approved_facts", "tracked_vendors"}  # key names and sizes; the run id is put in when it is sent
    words = "Monitor not run: BeaconTrack is not connected. Nothing was sent and nothing was spent."

    async def refused(session, today=None):
        return None, words, []

    monkeypatch.setattr(ai, "plan", refused)
    again = await audits_preflight.dry_run(db_session, "ai_answers")
    assert again["would_run"] is False and again["refusal"]["text"] == words
    run = (await api.post(f"{BASE}/audits/ai_answers/run", headers=ceo)).json()
    assert run["summary"] == words and not studio.calls  # stored unchanged as the run's summary, no paid call


def test_part_words_and_the_calls_kept_for_later():
    assert audits_ai_chain.failed_words("boom", {"part": 2, "of": 3}) == "Part 2 of 3 failed: boom"
    assert audits_ai_chain.failed_words("boom", {"part": 1, "of": 1}) == "boom" and audits_ai_chain.failed_words(None, {"part": 2, "of": 3}) is None
    built = ai.Plan({"run_date": "d", "beacon_domains": [], "approved_facts": [], "tracked_vendors": []}, _items(5), 5, 5)
    later = audits_ai_chain.later_calls(built)
    assert len(later) == 2 and all("crm_run_id" not in q for q in later) and [len(q["items"]) for q in later] == [2, 1]
