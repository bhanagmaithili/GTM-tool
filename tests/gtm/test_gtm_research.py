"""Account research: every point cites what the run actually saw, and a person's edits are never overwritten."""
from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from decimal import Decimal
from types import SimpleNamespace

from sqlalchemy import text

from gtm.modules.accounts.service import mark_provenance
from gtm.modules.research import account as account_research
from gtm.modules.research import agent, runs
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
    assert [s["title"] for s in content["signals"]] == ["Hiring implementation consultants"]  # an unsourced signal is dropped
    assert content["approach"]["who_first"][0]["prospect"] is not None and content["approach"]["next_steps"] == ["Email the VP"]
    assert content["verdict"]["score"] == 10
    assert any(s["kind"] == "crm" and s["ref"]["type"] == "prospect" for s in row.sources)
    await db_session.refresh(record)
    assert record.beacon_angle == "Typed by the AE"  # a person wrote it: kept
    assert record.account_thesis.startswith("Appian runs long") and record.why_now == "Old research text" or record.why_now.startswith("•")
    assert set(content["fields_written"]) >= {"account_thesis", "description", "outbound_summary"}
    request = client.requests[0]
    assert request["model"] == "claude-opus-5-5" and request["fallbacks"] == "default"
    assert [t.get("type", t.get("name")) for t in request["tools"]][:2] == ["web_search_20260209", "web_fetch_20260209"]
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
