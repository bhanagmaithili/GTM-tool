"""A4-2: the AI answers audit's per-engine numbers become metric values: additive, import-tolerant, once per day, typed numbers win."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import select

from gtm.modules.marketing_plan.aeo_metrics import SOURCE, engine_slug, take_in
from gtm.modules.marketing_plan.metric_models import MetricValueRecord

NOW = datetime(2026, 11, 17, 6, 0)


async def _rows(session):
    return {(r.metric_key, r.as_of.date().isoformat()): r for r in (await session.scalars(select(MetricValueRecord))).all()}


def test_engine_names_become_key_safe_slugs():
    assert engine_slug("ChatGPT Search") == "chatgpt_search" and engine_slug(" Google AI Overviews!") == "google_ai_overviews" and engine_slug(None) == ""


async def test_an_answer_without_a_metrics_block_writes_nothing(db_session):
    assert await take_in(db_session, {"findings": [], "summary": "ok"}, NOW) == []
    assert await take_in(db_session, {"metrics": "not a list"}, NOW) == []
    assert await _rows(db_session) == {}


async def test_each_engine_writes_its_own_keys_and_a_repeat_replaces_not_doubles(db_session):
    out = {"metrics": [{"engine": "ChatGPT", "mentions": 12, "citations": "3", "share_of_voice": "18.5%", "as_of": "2026-11-16"}, {"engine": "Perplexity", "visibility": 4}]}
    assert await take_in(db_session, out, NOW) == []
    await take_in(db_session, out, NOW)
    await db_session.flush()
    rows = await _rows(db_session)
    assert rows[("aeo_chatgpt_mentions", "2026-11-16")].value == 12 and rows[("aeo_chatgpt_citations", "2026-11-16")].value == 3
    assert rows[("aeo_chatgpt_share_of_voice", "2026-11-16")].unit == "percent" and rows[("aeo_chatgpt_share_of_voice", "2026-11-16")].value == 18.5
    assert rows[("aeo_perplexity_share_of_voice", "2026-11-17")].value == 4  # no as_of: the run's day
    assert len(rows) == 4 and all(r.source == SOURCE for r in rows.values())


async def test_bad_entries_are_skipped_with_a_reason_and_the_rest_still_land(db_session):
    out = {"metrics": ["junk", {"mentions": 1}, {"engine": "Claude", "mentions": -2, "citations": True, "share_of_voice": 140}, {"engine": "Gemini", "mentions": 7}]}
    skipped = await take_in(db_session, out, NOW)
    await db_session.flush()
    rows = await _rows(db_session)
    assert list(rows) == [("aeo_gemini_mentions", "2026-11-17")] and len(skipped) == 5


async def test_a_typed_number_for_the_same_day_wins(db_session):
    db_session.add(MetricValueRecord(metric_key="aeo_chatgpt_mentions", value=99, unit="count", as_of=datetime(2026, 11, 17), source="Typed by Vinay"))
    await db_session.flush()
    skipped = await take_in(db_session, {"metrics": [{"engine": "ChatGPT", "mentions": 5}]}, NOW)
    await db_session.flush()
    rows = await _rows(db_session)
    assert rows[("aeo_chatgpt_mentions", "2026-11-17")].value == 99 and len(rows) == 1 and "typed number" in skipped[0]


from tests.gtm.test_gtm_marketing_audits import BASE, TOKEN, _plan, studio  # noqa: E402,F401
from tests.gtm.test_gtm_marketing_control import _person  # noqa: E402


async def test_the_ai_answers_callback_files_findings_and_writes_the_numbers_and_a_bad_block_loses_nothing(api, db_session, studio, monkeypatch):  # noqa: F811
    import json

    from gtm.modules.marketing_plan import audits_in_ai_answers

    item = {"question_id": "q1", "question": "p", "engine": "chatgpt", "answer_text": "a", "cited_urls": [], "previous": None, "beacon_cited": False, "priority": 1}
    built = audits_in_ai_answers.Plan({"run_date": "2026-11-24", "beacon_domains": ["beacon.li"], "approved_facts": ["f"], "tracked_vendors": ["Acme"]}, [item], 1, 1)

    async def planned(session, today=None):  # the monitor now reads BeaconTrack before any run (its plan); here it has an answer to send
        return built, None, []

    monkeypatch.setattr(audits_in_ai_answers, "plan", planned)

    owner, ceo = await _person(db_session, "ceo")
    await _plan(db_session, owner)
    await api.post(f"{BASE}/audits/load", headers=ceo)
    await api.put(f"{BASE}/audits/switch", json={"enabled": True}, headers=ceo)
    await api.patch(f"{BASE}/audits/ai_answers", json={"enabled": True}, headers=ceo)
    run = await api.post(f"{BASE}/audits/ai_answers/run", headers=ceo)
    assert run.status_code == 202, run.text
    payload = {"findings": [{"title": "Not cited for 'implementation automation'", "detail": "x"}], "summary": "ok", "complete": True, "metrics": [{"engine": "ChatGPT", "mentions": 5, "as_of": "2026-11-16"}]}
    body = {"requestMetadata": {"metadata": {"crm_run_id": run.json()["id"]}}, "agent_response": {"result": json.dumps(payload)}}
    assert (await api.post(f"{BASE}/audits/callback", json=body, headers=TOKEN)).json() == {"ok": True}
    rows = await _rows(db_session)
    assert rows[("aeo_chatgpt_mentions", "2026-11-16")].value == 5
    found = (await api.get(f"{BASE}/audits/ai_answers/findings", headers=ceo)).json()
    assert [f["title"] for f in found] == ["Not cited for 'implementation automation'"]


async def test_m3s_engines_names_are_read_and_the_share_comes_from_mentions_over_prompts(db_session):
    out = {"engines": [{"engine": "perplexity", "prompts_checked": 40, "mentioned": 10, "cited": 4, "checked_on": "2026-11-16"}]}
    assert await take_in(db_session, out, NOW) == []
    await db_session.flush()
    rows = await _rows(db_session)
    assert rows[("aeo_perplexity_share_of_voice", "2026-11-16")].value == 25 and rows[("aeo_perplexity_mentions", "2026-11-16")].value == 10
    assert rows[("aeo_perplexity_citations", "2026-11-16")].value == 4 and rows[("aeo_perplexity_prompts_checked", "2026-11-16")].value == 40
