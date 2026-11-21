# ruff: noqa: F811  (the sealed fixture is imported from test_gtm_tool_sync and named as a test argument)
"""BeaconTrack (Supabase) tool connection: a service_role or secret key is refused before anything is stored or sent, Test connection lists the tables, only the two chosen tables are read,
the answers become the AEO numbers through the A4-2 writer, a typed number wins, nothing is ever written to BeaconTrack, and a spec without optional fields behaves as before."""
from __future__ import annotations

import base64
import json
from dataclasses import replace
from datetime import date

import httpx
import pytest
from sqlalchemy import func, select

from gtm.integrations import beacontrack as bt
from gtm.integrations.beacontrack import BeaconTrack
from gtm.integrations.brevo import ToolError
from gtm.modules.marketing_plan.metric_models import MetricValueRecord
from gtm.modules.tool_sync import registry, service
from gtm.modules.tool_sync.models import ToolConnection
from tests.gtm.test_gtm_tool_sync import BASE, _admin, sealed  # noqa: F401

URL = "https://abcd1234.supabase.co"
MONDAY = date(2026, 11, 9)  # the week 9 to 15 Nov: its Sunday is the 15th


def _jwt(role: str) -> str:
    part = lambda d: base64.urlsafe_b64encode(json.dumps(d).encode()).rstrip(b"=").decode()  # noqa: E731
    return f"{part({'alg': 'HS256'})}.{part({'role': role, 'iss': 'supabase'})}.sig"


ANON, SERVICE = _jwt("anon"), _jwt("service_role")

OPENAPI = {"definitions": {"prompts": {"properties": {"id": {}, "text": {}}}, "answers": {"properties": {"engine": {}, "prompt_id": {}, "brand_mentioned": {}, "brand_cited": {}, "created_at": {}}}, "internal_notes": {"properties": {"x": {}}}}}
ANSWERS = [
    {"engine": "chatgpt", "prompt_id": 1, "brand_mentioned": True, "brand_cited": True, "created_at": "2026-11-10T08:00:00"},
    {"engine": "chatgpt", "prompt_id": 2, "brand_mentioned": False, "brand_cited": False, "created_at": "2026-11-11T08:00:00"},
    {"engine": "chatgpt", "prompt_id": 3, "brand_mentioned": True, "brand_cited": False, "created_at": "2026-11-12T08:00:00"},
    {"engine": "chatgpt", "prompt_id": 4, "brand_mentioned": False, "brand_cited": False, "created_at": "2026-11-12T09:00:00"},
    {"engine": "perplexity", "prompt_id": 1, "brand_mentioned": True, "brand_cited": True, "created_at": "2026-11-13T08:00:00"},
]


def _handler(seen, *, listing=True):
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path, dict(request.headers), request.url.params.multi_items()))
        assert request.headers["apikey"] == ANON and request.headers["authorization"] == f"Bearer {ANON}"
        if request.url.path == "/rest/v1/":
            return httpx.Response(200, json=OPENAPI) if listing else httpx.Response(401, json={"message": "permission denied"})
        if request.url.path == "/rest/v1/prompts":
            return httpx.Response(200, json=[{"id": i, "text": "p"} for i in range(1, 41)])
        if request.url.path == "/rest/v1/answers":
            query = dict(request.url.params.multi_items())
            if query.get("limit") == "1":
                return httpx.Response(200, json=ANSWERS[:1])
            return httpx.Response(200, json=ANSWERS)
        return httpx.Response(404)

    return handler


def _use(monkeypatch, seen, **kw):
    def make(values):
        return BeaconTrack(values["project_url"], values["anon_key"], values.get("prompts_table"), values.get("answers_table"), httpx.AsyncClient(transport=httpx.MockTransport(_handler(seen, **kw))))

    monkeypatch.setitem(registry.SPECS, "beacontrack", replace(registry.SPECS["beacontrack"], make_client=make))


def test_only_a_publishable_key_and_a_project_url_pass_the_guards():
    assert bt.check_key(ANON) == ANON and bt.check_key("sb_publishable_abc") == "sb_publishable_abc"
    for bad in (SERVICE, "sb_secret_xyz", _jwt("authenticated"), "not-a-key", "a.b.c", ""):
        with pytest.raises(ToolError):
            bt.check_key(bad)
    assert bt.check_url("https://abcd1234.supabase.co/") == "https://abcd1234.supabase.co"
    for bad in ("http://abcd.supabase.co", "https://evil.example.com", "https://abcd.supabase.co/rest/v1", "https://abcd.supabase.co?x=1", ""):
        with pytest.raises(ToolError):
            bt.check_url(bad)


async def test_a_service_role_key_is_refused_on_save_and_nothing_is_stored(api, db_session, sealed):
    h = await _admin(db_session)
    refused = await api.put(f"{BASE}/beacontrack/values", json={"values": {"project_url": URL, "anon_key": SERVICE}}, headers=h)
    assert refused.status_code == 422 and "service_role" in refused.text and SERVICE not in refused.text
    assert await db_session.scalar(select(func.count()).select_from(ToolConnection).where(ToolConnection.tool == "beacontrack")) == 0
    bad_url = await api.put(f"{BASE}/beacontrack/values", json={"values": {"project_url": "https://evil.example.com", "anon_key": ANON}}, headers=h)
    assert bad_url.status_code == 422


async def test_it_is_ready_with_the_url_and_key_alone_and_the_tables_are_optional(api, db_session, sealed):
    h = await _admin(db_session)
    saved = (await api.put(f"{BASE}/beacontrack/values", json={"values": {"project_url": URL, "anon_key": ANON}}, headers=h)).json()
    assert saved["ready"] is True and saved["enabled"] is False
    assert ANON not in json.dumps(saved) and {f["name"]: f["saved"] for f in saved["fields"]} == {"project_url": True, "anon_key": True, "prompts_table": False, "answers_table": False, "display_name": False}
    assert (await api.put(f"{BASE}/beacontrack/values", json={"values": {"answers_table": "Answers; drop"}}, headers=h)).status_code == 422


async def test_test_connection_lists_the_tables_and_the_chosen_columns_and_only_reads(api, db_session, sealed, monkeypatch):
    h = await _admin(db_session)
    seen: list = []
    _use(monkeypatch, seen)
    await api.put(f"{BASE}/beacontrack/values", json={"values": {"project_url": URL, "anon_key": ANON}}, headers=h)
    first = (await api.post(f"{BASE}/beacontrack/test", headers=h)).json()
    assert first["ok"] and "3 tables or views are exposed: answers, internal_notes, prompts" in first["message"] and "Choose the prompts and answers tables" in first["message"]
    await api.put(f"{BASE}/beacontrack/values", json={"values": {"answers_table": "answers"}}, headers=h)
    second = (await api.post(f"{BASE}/beacontrack/test", headers=h)).json()
    assert "answers: brand_cited, brand_mentioned, created_at, engine, prompt_id" in second["message"]
    assert {m for m, *_ in seen} == {"GET"} and {p for _, p, *_ in seen} == {"/rest/v1/"}


async def test_a_hidden_table_list_is_a_finding_not_an_error(api, db_session, sealed, monkeypatch):
    h = await _admin(db_session)
    _use(monkeypatch, [], listing=False)
    await api.put(f"{BASE}/beacontrack/values", json={"values": {"project_url": URL, "anon_key": ANON}}, headers=h)
    body = (await api.post(f"{BASE}/beacontrack/test", headers=h)).json()
    assert body["ok"] and "does not list its tables" in body["message"]


async def test_the_dry_run_keeps_nothing_and_the_real_run_writes_the_aeo_numbers_for_the_weeks_sunday(api, db_session, sealed, monkeypatch):
    h = await _admin(db_session)
    seen: list = []
    _use(monkeypatch, seen)
    await api.put(f"{BASE}/beacontrack/values", json={"values": {"project_url": URL, "anon_key": ANON, "prompts_table": "prompts", "answers_table": "answers"}}, headers=h)
    spec = registry.SPECS["beacontrack"]
    dry = await service.sync_period(db_session, spec, await service._client(db_session, spec), MONDAY, dry_run=True)
    assert dry.numbers["aeo_prompts_tracked"] == 40 and dry.numbers["aeo_engines"] == 2
    assert dry.numbers["aeo_numbers_written"] == 12  # 2 engines x (mentions, citations, prompts_checked, share_of_voice) + the tile numbers (mentioned, rate chatgpt, rate perplexity, rate all)
    assert (await db_session.scalars(select(MetricValueRecord))).all() == []
    await service.sync_period(db_session, spec, await service._client(db_session, spec), MONDAY, dry_run=False)
    await db_session.flush()
    rows = {(r.metric_key, r.as_of.date().isoformat()): r for r in (await db_session.scalars(select(MetricValueRecord))).all()}
    assert rows[("aeo_chatgpt_prompts_checked", "2026-11-15")].value == 4 and rows[("aeo_chatgpt_mentions", "2026-11-15")].value == 2
    assert rows[("aeo_chatgpt_citations", "2026-11-15")].value == 1 and rows[("aeo_chatgpt_share_of_voice", "2026-11-15")].value == 50
    assert rows[("aeo_perplexity_share_of_voice", "2026-11-15")].value == 100 and rows[("aeo_prompts_tracked", "2026-11-15")].value == 40
    assert rows[("beacontrack_prompts_tracked", "2026-11-15")].value == 40  # the keys the A. Be found tiles read
    assert rows[("beacontrack_prompts_mentioned", "2026-11-15")].value == 3 and rows[("beacontrack_mention_rate_chatgpt", "2026-11-15")].value == 50
    assert rows[("beacontrack_mention_rate_perplexity", "2026-11-15")].value == 100 and rows[("beacontrack_mention_rate_all", "2026-11-15")].value == 60
    assert all(r.source in ("BeaconTrack sync", "BeaconTrack sync sync") or r.source.startswith("BeaconTrack") for r in rows.values())
    assert {m for m, *_ in seen} == {"GET"} and "internal_notes" not in " ".join(p for _, p, *_ in seen)  # only the two chosen tables are read
    answers_call = next(q for _, p, _, q in seen if p == "/rest/v1/answers" and ("limit", "1") not in q)
    assert ("created_at", "gte.2026-11-09T00:00:00") in answers_call and ("created_at", "lt.2026-11-16T00:00:00") in answers_call


async def test_a_number_someone_typed_for_the_same_key_and_day_wins(api, db_session, sealed, monkeypatch):
    h = await _admin(db_session)
    _use(monkeypatch, [])
    await api.put(f"{BASE}/beacontrack/values", json={"values": {"project_url": URL, "anon_key": ANON, "answers_table": "answers"}}, headers=h)
    db_session.add(MetricValueRecord(metric_key="aeo_chatgpt_mentions", value=99, unit="count", as_of=__import__("datetime").datetime(2026, 11, 15), source="Typed by Vinay"))
    await db_session.flush()
    spec = registry.SPECS["beacontrack"]
    await service.sync_period(db_session, spec, await service._client(db_session, spec), MONDAY, dry_run=False)
    await db_session.flush()
    typed = (await db_session.scalars(select(MetricValueRecord).where(MetricValueRecord.metric_key == "aeo_chatgpt_mentions"))).all()
    assert [(r.value, r.source) for r in typed] == [(99, "Typed by Vinay")]


async def test_with_no_answers_table_chosen_the_run_says_so_and_reads_nothing_else(api, db_session, sealed, monkeypatch):
    h = await _admin(db_session)
    seen: list = []
    _use(monkeypatch, seen)
    await api.put(f"{BASE}/beacontrack/values", json={"values": {"project_url": URL, "anon_key": ANON}}, headers=h)
    spec = registry.SPECS["beacontrack"]
    with pytest.raises(ToolError, match="Choose the prompts and answers tables first"):
        await service.sync_period(db_session, spec, await service._client(db_session, spec), MONDAY, dry_run=True)
    assert seen == []


async def test_the_dry_run_route_never_500s_a_refusal_or_a_surprise_is_a_plain_message(api, db_session, sealed, monkeypatch):
    h = await _admin(db_session)
    _use(monkeypatch, [])
    await api.put(f"{BASE}/beacontrack/values", json={"values": {"project_url": URL, "anon_key": ANON}}, headers=h)
    unset = await api.post(f"{BASE}/beacontrack/dry-run", headers=h)  # tables not chosen yet: what Test connection leads to
    assert unset.status_code == 422 and "Choose the prompts and answers tables first" in unset.text
    await api.put(f"{BASE}/beacontrack/values", json={"values": {"prompts_table": "prompts", "answers_table": "answers"}}, headers=h)

    async def boom(*_a, **_k):
        raise TypeError("an unexpected row shape")

    monkeypatch.setattr("gtm.modules.marketing_plan.aeo_metrics.take_in", boom)
    surprise = await api.post(f"{BASE}/beacontrack/dry-run", headers=h)
    assert surprise.status_code == 422 and "unexpected error" in surprise.text and "row shape" not in surprise.text


async def test_an_answers_table_without_the_columns_names_what_is_missing_and_writes_nothing(db_session):
    from gtm.modules.tool_sync.beacontrack_spec import engines_block

    with pytest.raises(ToolError, match="no column for: engine, mentioned"):
        engines_block([{"x": 1}], ["x"], date(2026, 11, 15))


def test_tools_without_optional_fields_behave_exactly_as_before():
    assert [s.tool for s in registry.SPECS.values() if any(f.optional and f.name != "display_name" for f in s.fields)] == ["linkedin_page", "linkedin_ads", "linkedin_leads", "beacontrack", "reddit_api"]  # the optional name every card carries is not one of them
    assert [s.tool for s in registry.SPECS.values() if s.check is not None] == ["linkedin_page", "linkedin_ads", "linkedin_leads", "beacontrack"]
    brevo = registry.SPECS["brevo"]
    row = ToolConnection(tool="brevo", enabled=False, settings={})
    assert service._ready(brevo, row) is False  # the one required field is missing: still not ready


async def test_the_real_answers_table_with_platform_query_cited_and_cited_url_is_read(db_session):
    """Production's columns: cited, cited_url, created_at, id, platform, query, rank, response_snippet, sentiment, site_id (no `mentioned`)."""
    from datetime import date

    from gtm.modules.tool_sync.beacontrack_spec import engines_block

    columns = ["cited", "cited_url", "created_at", "id", "platform", "query", "rank", "response_snippet", "sentiment", "site_id"]
    rows = [
        {"platform": "ChatGPT", "query": "best ai", "cited": True, "cited_url": "https://beacon.li/a"},
        {"platform": "ChatGPT", "query": "best ai", "cited": False, "cited_url": None},
        {"platform": "ChatGPT", "query": "crm tools", "cited": None, "cited_url": ""},
        {"platform": "ChatGPT", "query": "other", "cited": "true", "cited_url": None},
        {"platform": "Gemini", "query": "best ai", "cited": "no", "cited_url": None},
        {"platform": "Gemini", "query": "crm tools", "cited": 1, "cited_url": "https://beacon.li/b"},
    ]
    block = {b["engine"]: b for b in engines_block(rows, columns, date(2026, 11, 15))}
    assert block["ChatGPT"]["prompts_checked"] == 3 and block["ChatGPT"]["mentioned"] == 2 and block["ChatGPT"]["cited"] == 2
    assert block["Gemini"]["prompts_checked"] == 2 and block["Gemini"]["mentioned"] == 1
    # a table that does have `mentioned` still prefers it
    both = engines_block([{"platform": "X", "query": "q", "mentioned": True, "cited": False}], columns + ["mentioned"], date(2026, 11, 15))
    assert both[0]["mentioned"] == 1 and both[0]["cited"] == 0
