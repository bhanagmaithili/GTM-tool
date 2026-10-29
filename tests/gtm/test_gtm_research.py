"""Account research: every point cites what the run actually saw, and a person's edits are never overwritten."""
from __future__ import annotations

import json
import uuid
from contextlib import asynccontextmanager
from decimal import Decimal
from types import SimpleNamespace

import httpx
from sqlalchemy import select, text

from gtm.integrations import treg
from gtm.modules.accounts.service import mark_provenance
from gtm.modules.assistant.usage import model_label
from gtm.modules.research import account as account_research
from gtm.modules.research import agent, runs, web
from gtm.modules.research.models import ResearchBrief
from gtm.modules.research.sources import Registry, Source, normalize
from gtm.platform import ai
from gtm.platform.auth import Actor
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import add_activity, bearer, make_account, make_prospect, make_user, token_for

PAGE, NEWS = "https://www.appian.com/careers/", "https://news.example.com/appian-hires-vp?utm_source=x"


def claim(text: str, *sources: str) -> dict:
    return {"text": text, "sources": list(sources)}


def brief(prospect_key: str, note_key: str) -> dict:
    return {
        "thesis": claim("Appian runs long enterprise implementations with a big services team.", PAGE),
        "about": [claim("Low-code process automation platform.", "https://appian.com/careers")],
        "why_now": [claim("A new VP of Professional Services started in September.", NEWS), claim("Made up.", "https://never-seen.example/x")],
        "signals": [
            {"direction": "for", "kind": "hiring", "title": "Hiring implementation consultants", "detail": "Six open roles.", "when": "2026-10", "sources": [PAGE]},
            {"direction": "for", "kind": "funding", "title": "Unsourced", "detail": "No page says so.", "when": "", "sources": []},
            {"direction": "against", "kind": "launch", "detail": "Ships its own AI tooling for builders. That competes.", "sources": [PAGE]},
        ],
        "beacon_angle": [claim("Implementation Studio shortens their go-lives.", PAGE, "knowledge:none")],
        "implementation": [], "competitors": [],
        "approach": {"opener": "Saw you're hiring six implementation consultants.", "channels": "Email, then a call.",
                     "next_steps": ["Email the VP", "  "], "who_first": [{"role": "VP Professional Services", "why": "Owns delivery.", "prospect": prospect_key}]},
        "outbound_summary": [claim("We emailed twice; no reply yet.", note_key)],
        "rep_feedback": [],
        "verdict": {"fit": "strong", "score": 14, "why": [claim("Long implementations.", PAGE)], "risks": [], "confidence": "medium"},
    }  # fmt: skip


class FakeStream:
    def __init__(self, message):
        self.message = message

    async def get_final_message(self):
        return self.message


class FakeClient:
    """Answers like the API: a paused turn with search results, then the hand-in."""

    def __init__(self, handed: dict, tool: str = "hand_in_account_research"):
        usage = SimpleNamespace(input_tokens=1000, output_tokens=500, cache_read_input_tokens=0, cache_creation_input_tokens=0,
                                server_tool_use=SimpleNamespace(web_search_requests=2))  # fmt: skip
        results = [SimpleNamespace(url=PAGE, title="Careers at Appian", page_age="2 days ago"), SimpleNamespace(url=NEWS, title="Appian hires a VP")]
        searched = [SimpleNamespace(type="server_tool_use", name="web_search", input={"query": "appian"}),
                    SimpleNamespace(type="web_search_tool_result", content=results)]  # fmt: skip
        self.replies = [SimpleNamespace(model="claude-opus-5-5", stop_reason="pause_turn", usage=usage, content=searched),
                        SimpleNamespace(model="claude-opus-5-5", stop_reason="tool_use", usage=usage,
                                        content=[SimpleNamespace(type="tool_use", id="toolu_1", name=tool, input=handed)])]  # fmt: skip
        self.requests: list[dict] = []
        self.messages = SimpleNamespace(stream=self._stream)
        self.beta = SimpleNamespace(messages=SimpleNamespace(stream=self._stream))

    @asynccontextmanager
    async def _stream(self, **request):
        self.requests.append(request)
        yield FakeStream(self.replies.pop(0))


def test_sources_are_one_spelling_per_page_and_only_what_the_run_saw_can_be_cited():
    registry = Registry()
    registry.add_web("https://www.Appian.com/careers/?utm_source=li#top", "Careers")
    registry.add(Source("crm:prospect:1", "crm", "Ana Ruiz"))
    assert normalize("http://www.appian.com/careers/") == normalize("https://appian.com/careers") == "https://appian.com/careers"
    assert registry.cite(["https://appian.com/careers", "https://elsewhere.example", "crm:prospect:1", "crm:prospect:2"]) == [1, 2]
    assert [s["title"] for s in registry.cited()] == ["Careers", "Ana Ruiz"] and registry.cited()[0]["domain"] == "appian.com"


def test_the_hand_in_schema_names_every_field_and_allows_nothing_else():
    schema = agent.hand_in("hand_in", "Hand it in.", account_research.Brief)["input_schema"]

    def objects(node):
        if isinstance(node, dict):
            if node.get("type") == "object":
                yield node
            for value in node.values():
                yield from objects(value)
        elif isinstance(node, list):
            for value in node:
                yield from objects(value)

    found = list(objects(schema))
    assert found and all(o["additionalProperties"] is False and set(o["required"]) == set(o["properties"]) for o in found)
    assert "$ref" not in str(schema) and "$defs" not in schema


async def test_a_run_keeps_what_it_can_source_and_fills_only_fields_nobody_typed(db_session, monkeypatch):
    user = await make_user(db_session, role="admin", name="Ada Admin")
    account = await make_account(db_session, name="Appian", domain="appian.com")
    vp = await make_prospect(db_session, account, first_name="Vic", last_name="Pro", title="VP Professional Services")
    note = await add_activity(db_session, contact_id=vp, type="email", email_from="ada@beacon.li", email_to="vic@appian.com",
                              email_subject="Implementation timelines", created_at=utc_now_naive())  # fmt: skip
    await db_session.execute(text("UPDATE companies SET beacon_angle = 'Typed by the AE', why_now = 'Old research text' WHERE id = :id"), {"id": account})
    from gtm.modules.accounts.models import AccountRecord

    record = await db_session.get(AccountRecord, account)
    mark_provenance(record, ["beacon_angle"], "manual", user)
    await db_session.commit()

    client = FakeClient(brief(f"crm:prospect:{vp}", f"crm:activity:{note}"))
    monkeypatch.setattr(ai, "claude_client", lambda: client)
    actor = Actor(user_id=user, email="ada@beacon.li", name="Ada Admin", role="admin")
    started, new = await runs.start(db_session, "account", user, account_id=account)
    assert new and (await runs.start(db_session, "account", user, account_id=account))[1] is False  # one run at a time

    @asynccontextmanager
    async def sessions():
        yield db_session

    await account_research.research(sessions, started.id, account, actor)

    row = await db_session.get(ResearchBrief, started.id)
    assert row.status == "ready" and row.searches == 4 and row.cost_usd > Decimal("0.04")  # what the usage billed, both requests
    content = row.content
    urls = [s["url"] for s in row.sources if s["kind"] == "web"]
    assert urls == [PAGE, NEWS]  # cited in order; the page nobody saw is gone
    assert [c["cites"] for c in content["why_now"]] == [[2], []]
    # An unsourced signal is dropped; one handed in without a title takes the first words of its detail.
    assert [s["title"] for s in content["signals"]] == ["Hiring implementation consultants", "Ships its own AI tooling for builders"]
    assert content["approach"]["who_first"][0]["prospect"] is not None and content["approach"]["next_steps"] == ["Email the VP"]
    assert content["verdict"]["score"] == 10
    assert any(s["kind"] == "crm" and s["ref"]["type"] == "prospect" for s in row.sources)
    await db_session.refresh(record)
    assert record.beacon_angle == "Typed by the AE"  # a person wrote it: kept
    assert record.account_thesis.startswith("Appian runs long") and record.why_now == "Old research text" or record.why_now.startswith("•")
    assert set(content["fields_written"]) >= {"account_thesis", "description", "outbound_summary"}
    request = client.requests[0]
    # Haiku 5.5 by default: the basic web tools, and no refusal fallback (it has none).
    assert request["model"] == "claude-haiku-5-5" and "fallbacks" not in request
    assert [t.get("type", t.get("name")) for t in request["tools"]][:2] == ["web_search_20250305", "web_fetch_20250910"]
    assert len(client.requests) == 2  # the paused turn was continued, not nudged


async def test_the_api_starts_one_run_and_reads_it_back(api, db_session):
    rep = await make_user(db_session, role="ae", name="Rae Rep")
    account = await make_account(db_session, name="Quiet Co", assigned_to_id=rep)
    token = token_for(rep)

    empty = (await api.get(f"/api/v2/accounts/{account}/research", headers=bearer(token))).json()
    assert empty["run"] is None and empty["brief"] is None and empty["sources"] == []

    started = await api.post(f"/api/v2/accounts/{account}/research", headers=bearer(token))
    assert started.status_code == 202, started.text
    # No AI key in tests: the background run fails and says why, instead of hanging.
    after = (await api.get(f"/api/v2/accounts/{account}/research", headers=bearer(token))).json()
    assert after["run"]["status"] == "failed" and "AI" in after["run"]["error"] and after["run"]["requested_by"]["name"] == "Rae Rep"

    outsider = token_for(await make_user(db_session, role="sdr"), "sdr")
    assert (await api.post(f"/api/v2/accounts/{account}/research", headers=bearer(outsider))).status_code == 403
    assert (await api.get(f"/api/v2/accounts/{uuid.uuid4()}/research", headers=bearer(token))).status_code == 404


async def test_opus_or_sonnet_get_filtered_web_tools_and_the_refusal_fallback(db_session, monkeypatch):
    from gtm.modules.research import agent

    client = FakeClient(brief("", ""))
    monkeypatch.setattr(ai, "claude_client", lambda: client)
    registry = Registry()
    tool = agent.hand_in("hand_in_account_research", "Hand it in.", account_research.Brief)
    result = await agent.run(client, db_session, model="claude-opus-5-5", system=[], prompt="Research.", tool=tool, schema=account_research.Brief,
                             registry=registry, feature="zippy.research.account", user_id=None)  # fmt: skip
    request = client.requests[0]
    assert result.brief is not None and request["fallbacks"] == "default" and request["betas"] == ["server-side-fallback-2026-07-01"]
    assert [t["type"] for t in request["tools"][:2]] == ["web_search_20260209", "web_fetch_20260209"]


class BrowsingClient(FakeClient):
    """Answers like the API with our own web tools: two searches at once, a page read, then the hand-in."""

    def __init__(self, handed: dict):
        super().__init__(handed)
        usage = SimpleNamespace(input_tokens=1000, output_tokens=500, cache_read_input_tokens=0, cache_creation_input_tokens=0)

        def turn(*blocks, stop="tool_use"):
            return SimpleNamespace(model="claude-haiku-5-5", stop_reason=stop, usage=usage, content=list(blocks))

        def use(id_, name, **asked):
            return SimpleNamespace(type="tool_use", id=id_, name=name, input=asked)

        self.replies = [turn(use("s1", "web_search", query="appian hiring"), use("s2", "web_search", query="appian news", recent=True)),
                        turn(use("f1", "web_fetch", url=PAGE)),
                        turn(use("h1", "hand_in_account_research", **handed))]  # fmt: skip

    @asynccontextmanager
    async def _stream(self, **request):
        self.requests.append({**request, "messages": list(request["messages"])})  # as sent: the run keeps adding to its list
        yield FakeStream(self.replies.pop(0))


def treg_api(seen: list[httpx.Request], routes: dict[str, httpx.Response]) -> httpx.MockTransport:
    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return routes.get(request.url.path.removeprefix("/call/"), httpx.Response(404, json={}))

    return httpx.MockTransport(handle)


def billed(micro: int, status: int = 200, **body) -> httpx.Response:
    return httpx.Response(status, json=body, headers={"x-treg-cost-micro": str(micro)})


async def test_with_treg_a_run_searches_and_reads_through_our_tools_and_logs_each_call(db_session, monkeypatch):
    user = await make_user(db_session, role="ae", name="Rae Rep")
    seen: list[httpx.Request] = []
    routes = {
        "serper.web.search": billed(1000, organic=[{"title": "Careers at Appian", "link": PAGE, "snippet": "Six open roles.", "date": "2 days ago"},
                                                  {"title": "Appian hires a VP", "link": NEWS}, {"title": "No link"}]),
        "tinyfish.web.fetch": billed(0, results=[{"url": PAGE, "title": "Careers", "text": "We're hiring [six consultants](https://x.example/jobs). " * 12}]),
    }  # fmt: skip
    monkeypatch.setattr(web, "client", lambda tags: treg.TregClient("tok", tags=tags, transport=treg_api(seen, routes)))
    client, registry = BrowsingClient(brief("", "")), Registry()
    tool = agent.hand_in("hand_in_account_research", "Hand it in.", account_research.Brief)
    result = await agent.run(client, db_session, model="claude-haiku-5-5", system=[], prompt="Research.", tool=tool, schema=account_research.Brief,
                             registry=registry, feature="zippy.research.account", user_id=user, searches=1, fetches=2)  # fmt: skip

    first = client.requests[0]
    assert result.brief is not None and len(client.requests) == 3 and first["cache_control"] == {"type": "ephemeral"}
    assert [t["name"] for t in first["tools"]] == ["web_search", "web_fetch", "hand_in_account_research"] and "type" not in first["tools"][0]
    # Two searches asked at once with one left: the first ran, the second was told to hand in.
    found, refused = client.requests[1]["messages"][-1]["content"]
    assert f"1. Careers at Appian (2 days ago)\n{PAGE}\nSix open roles." in found["content"] and "No link" not in found["content"]
    assert refused["is_error"] and refused["tool_use_id"] == "s2" and "No searches left" in refused["content"]
    page = client.requests[2]["messages"][-1]["content"][0]["content"]
    assert page.startswith(f"Title: Careers\nURL: {PAGE}") and "hiring six consultants." in page and "x.example" not in page
    assert registry.cite([PAGE, NEWS]) == [1, 2]  # what the search showed is a source the brief can cite
    sent = seen[0]
    assert (sent.headers["x-treg-token"], sent.headers["x-treg-route-max-cost"]) == ("tok", "0.01")
    assert sent.headers["x-treg-meta"] == f"feature=zippy.research.account, user={user}"
    rows = (await db_session.execute(select(ai.AiCall.model, ai.AiCall.cost_usd).where(ai.AiCall.model.startswith("treg:")))).all()
    assert sorted(rows) == [("treg:serper.web.search", Decimal("0.001")), ("treg:tinyfish.web.fetch", Decimal("0"))]
    assert result.searches == 1 and result.cost == 3 * ai.cost("claude-haiku-5-5", SimpleNamespace(input_tokens=1000, output_tokens=500)) + Decimal("0.001")
    assert model_label("treg:serper.web.search") == "Web search · Serper" and model_label("treg:crawl4ai.web.scrape") == "Page read · Crawl4AI"


async def test_treg_falls_back_when_a_provider_fails_and_stops_when_the_balance_is_spent():
    seen: list[httpx.Request] = []
    routes = {"serper.web.search": billed(0, 500, message="upstream down"),
              "tinyfish.web.search": billed(0, results=[{"title": "Appian", "url": "https://appian.com", "snippet": "AI process automation"}])}  # fmt: skip
    reply = await treg.TregClient("tok", transport=treg_api(seen, routes)).search("appian", recent=True)
    assert [h.url for h in reply.hits] == ["https://appian.com"] and reply.error is None
    assert [c.endpoint for c in reply.calls] == ["serper.web.search", "tinyfish.web.search"] and not reply.calls[0].ok
    assert json.loads(seen[0].read()) == {"q": "appian", "num": 10, "tbs": "qdr:m"} and seen[1].url.params["after_date"]

    spent = httpx.Response(402, json={"error": "insufficient_balance", "balance_micro": 0, "top_up": "https://treg.to/billing"},
                           headers={"x-treg-error": "1"})  # fmt: skip
    seen.clear()
    reply = await treg.TregClient("tok", transport=treg_api(seen, {"serper.web.search": spent})).search("appian")
    assert reply.error == "the team's treg balance has run out" and len(seen) == 1  # no other provider gets round it


async def test_a_page_read_falls_back_when_tinyfish_finds_next_to_nothing():
    long = "# Appian careers\n\n![logo](https://x.example/l.png)\n" + "Join our [services team](https://appian.com/jobs).\n\n\n\n" * 1000
    routes = {"tinyfish.web.fetch": billed(0, results=[{"url": PAGE, "title": "", "text": "Skip to main content"}]),
              "crawl4ai.web.scrape": billed(150, markdown=long)}  # fmt: skip
    reply = await treg.TregClient("tok", transport=treg_api([], routes)).read(PAGE)
    page = reply.page
    assert page is not None and page.title == "Appian careers" and "x.example" not in page.text and "\n\n\n" not in page.text
    assert page.text.startswith("# Appian careers\n\nJoin our services team.") and page.text.endswith("[cut at 12,000 characters]")
    assert sum(c.cost for c in reply.calls) == Decimal("0.00015")


async def test_the_crm_history_lists_each_call_once_with_both_sides_and_a_recorded_meeting_once(db_session):
    from datetime import timedelta

    from gtm.modules.accounts.models import AccountRecord
    from gtm.modules.research import history
    from tests.gtm.factories import insert_row

    now = utc_now_naive()
    rep = await make_user(db_session, role="sdr")
    account_id = await make_account(db_session, name="Pairs Co", domain="pairs.example")
    dana = await make_prospect(db_session, account_id, first_name="Dana", email="dana@pairs.example")
    call = await add_activity(db_session, type="call", contact_id=dana, call_outcome="connected", created_by_id=rep, created_at=now - timedelta(days=2))
    invite = [{"email": "dana@pairs.example", "contact_id": str(dana)}]
    booked = await insert_row(db_session, "meetings", title="Pairs demo", company_id=account_id, scheduled_at=now - timedelta(days=1), status="scheduled",
                              external_source="google_calendar", attendees=invite, manually_linked=False, is_internal=False)  # fmt: skip
    recorded = await insert_row(db_session, "meetings", title="Pairs demo (tl;dv)", company_id=account_id, scheduled_at=now - timedelta(days=1, minutes=-3),
                                status="completed", external_source="tldv", attendees=invite, ai_summary="They want a pilot in Q1.",
                                manually_linked=False, is_internal=False)  # fmt: skip
    await add_activity(db_session, type="transcript", source="tldv", contact_id=dana, external_source_id="tldv:abc", content="Transcript", created_at=now - timedelta(days=1))

    crm = await account_research._crm(db_session, await db_session.get(AccountRecord, account_id), Registry(), now)
    assert crm.count(f"crm:activity:{call}") == 1 and f"[crm:activity:{call}] Both sides:" in crm

    found = await history.for_prospect(db_session, dana, "dana@pairs.example", Registry())
    keys = [t.key for t in found.touches]
    assert f"crm:meeting:{booked}" in keys and f"crm:meeting:{recorded}" not in keys  # the call once, as the calendar meeting
    assert not [k for k in keys if k.startswith("crm:activity:") and k != f"crm:activity:{call}"]  # tl;dv's transcript activity isn't another touch
    assert "pilot in Q1" in next(t.said for t in found.touches if t.key == f"crm:meeting:{booked}")
