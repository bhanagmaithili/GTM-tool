"""Suggest new topics, step one: a click saves the top Google results and a page from each of up to two competitors on the slot (shared daily cap), the author unticks the off-topic ones, and the Research agent gets only the kept pages, fetched first. Saving the brief never wipes them."""
from __future__ import annotations

from datetime import datetime

import pytest

from gtm.integrations import treg
from gtm.modules.content_plan import slots, topic_sources, trending
from gtm.modules.content_plan.schemas import SlotBrief
from gtm.modules.content_sequences import v2_research
from gtm.modules.content_sequences.v2_common import Source
from gtm.modules.marketing_backlog import inputs
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.errors import Conflict, Unprocessable
from tests.gtm.test_gtm_content_plan_research import BASE, _team
from tests.gtm.test_gtm_research_v2 import _slot

NOW = datetime(2026, 11, 27, 9, 0)


def _hit(n, title=None):
    return treg.Hit(f"https://www.site{n}.com/page-{n}", title or f"Result {n}", f"About result {n}", None)


class FakeWeb:
    def __init__(self, serp=None, exa=None, serp_calls=1):
        self.serp, self.exa, self.serp_calls, self.asked = serp or [], exa or {}, serp_calls, []

    async def search(self, query, *, recent=False):
        self.asked.append(("google", query))
        return treg.Reply(hits=list(self.serp), calls=[treg.Call("serper.web.search", 0, True, 5)] * self.serp_calls)

    async def search_exa(self, query, *, domain=None, count=5):
        self.asked.append(("exa", query))
        name = next((n for n in self.exa if n in query), None)
        return treg.Reply(hits=list(self.exa.get(name, [])), calls=[treg.Call("exa.web.search", 0, True, 5)])


async def _rivals(monkeypatch, names):
    async def fake(session):
        return names

    monkeypatch.setattr(inputs, "claim_competitors", fake)


async def test_a_click_saves_the_top_three_google_results_and_one_page_from_each_of_two_competitors(db_session, monkeypatch):
    run = await _slot(db_session, monkeypatch)
    await _rivals(monkeypatch, ["Rival A", "Rival B", "Rival C"])
    fake = FakeWeb(serp=[_hit(n) for n in range(1, 6)], exa={"Rival A": [_hit(10, "Rival A guide")], "Rival B": [_hit(11, "Rival B blog")]})
    out = await topic_sources.find(db_session, run, None, NOW, client=fake)
    assert [(i.kind, i.title) for i in out.items] == [("google", "Result 1"), ("google", "Result 2"), ("google", "Result 3"), ("competitor", "Rival A guide"), ("competitor", "Rival B blog")]
    assert out.searches == 3 and out.calls_left_today == 47 and all(i.kept for i in out.items)  # Rival C is not searched
    assert fake.asked[0] == ("google", "Why enterprise SaaS implementations run late") and out.items[3].summary.startswith("Rival A: ")
    assert [s.url for s in topic_sources.of(run)] == [i.url for i in out.items] and trending.used_today((await load_settings(db_session)).event_sweeps, NOW) == 3


async def test_a_typed_topic_wins_a_started_slot_and_a_missing_token_are_refused_and_the_cap_is_shared(db_session, monkeypatch):
    run = await _slot(db_session, monkeypatch)
    await _rivals(monkeypatch, [])
    fake = FakeWeb(serp=[_hit(1)])
    await topic_sources.find(db_session, run, "AI agents", NOW, client=fake)
    assert fake.asked == [("google", "AI agents")]
    row = await load_settings(db_session)
    row.event_sweeps = {**(row.event_sweeps or {}), trending.KEY: {"day": "2026-11-27", "calls": 50}}
    await db_session.flush()
    with pytest.raises(Conflict):
        await topic_sources.find(db_session, run, "x", NOW, client=FakeWeb())
    row.event_sweeps = {**(row.event_sweeps or {}), trending.KEY: {"day": "2026-11-27", "calls": 0}}
    monkeypatch.setattr(topic_sources.web, "client", lambda tags: None)
    with pytest.raises(Unprocessable):
        await topic_sources.find(db_session, run, "x", NOW)
    run.slot_state = "triggered"
    with pytest.raises(Conflict):
        await topic_sources.find(db_session, run, "x", NOW, client=FakeWeb())


async def test_the_author_keeps_only_some_and_only_a_saved_page_can_be_named(db_session, monkeypatch):
    run = await _slot(db_session, monkeypatch)
    await _rivals(monkeypatch, [])
    await topic_sources.find(db_session, run, "AI agents", NOW, client=FakeWeb(serp=[_hit(1), _hit(2), _hit(3)]))
    items = await topic_sources.keep(db_session, run, ["https://www.site2.com/page-2", "https://evil.example/never-saved"])
    assert [(i.url, i.kept) for i in items] == [("https://www.site1.com/page-1", False), ("https://www.site2.com/page-2", True), ("https://www.site3.com/page-3", False)]
    assert [k["url"] for k in topic_sources.kept_sources(run.brief)] == ["https://www.site2.com/page-2"]


async def test_saving_the_brief_keeps_the_sources(db_session, monkeypatch):
    run = await _slot(db_session, monkeypatch)
    await _rivals(monkeypatch, [])
    await topic_sources.find(db_session, run, "AI agents", NOW, client=FakeWeb(serp=[_hit(1)]))
    await slots.save_brief(db_session, run.id, SlotBrief(topic="A new topic"))
    assert [s.url for s in topic_sources.of(run)] == ["https://www.site1.com/page-1"]
    assert [s.url for s in (await slots.one(db_session, run.id)).web_sources] == ["https://www.site1.com/page-1"]


def test_the_research_agent_fetches_the_kept_pages_first_after_a_comparisons_own_addresses():
    brief = {"topic": "A topic", "reader": "VP", "competitor": "Rival", "competitor_urls": ["https://rival.com"], "web_sources": [
        {"title": "Kept", "url": "https://www.site1.com/a", "summary": "s", "kind": "google", "kept": True}, {"title": "Left out", "url": "https://www.site2.com/b", "summary": "", "kind": "google", "kept": False}]}
    out = v2_research.build(Source(channel="Comparison pages", channel_type="seo", brief=brief, old={"source_library": [{"title": "Beacon home", "url": "https://beacon.li", "summary": ""}]}), 60_000)
    assert out["seed_urls"] == ["https://rival.com", "https://www.site1.com/a", "https://beacon.li"]
    assert "https://www.site2.com/b" not in [s["url"] for s in out["source_library"]]


async def test_only_the_slots_people_can_click_and_it_lists_what_was_kept(api, db_session, monkeypatch):
    raghav, _ceo, _vinay, _harika, other = await _team(db_session)
    run = await _slot(db_session, monkeypatch)
    await db_session.commit()
    await _rivals(monkeypatch, [])
    monkeypatch.setattr(topic_sources.web, "client", lambda tags: FakeWeb(serp=[_hit(1), _hit(2)]))
    assert (await api.post(f"{BASE}/slots/{run.id}/web-sources", headers=other[1], json={})).status_code == 403
    got = await api.post(f"{BASE}/slots/{run.id}/web-sources", headers=raghav[1], json={"topic": "AI agents"})
    assert got.status_code == 200 and len(got.json()["items"]) == 2
    kept = await api.put(f"{BASE}/slots/{run.id}/web-sources", headers=raghav[1], json={"kept": ["https://www.site1.com/page-1"]})
    assert kept.status_code == 200 and [i["kept"] for i in kept.json()] == [True, False]
