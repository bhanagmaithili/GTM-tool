"""Trending topics for the LinkedIn channels: a click makes a few Exa searches within a daily cap of 50, stale and repeated results are dropped, nothing is written but the day's count, and only a planner can click."""
from __future__ import annotations

from datetime import datetime

import pytest

from gtm.integrations import treg
from gtm.modules.content_plan import trending
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.errors import Conflict, Unprocessable
from tests.gtm.test_gtm_content_plan_research import BASE, _team

NOW = datetime(2026, 11, 27, 9, 0)  # 14:30 IST: the 27th there too


class FakeWeb:
    def __init__(self, hits=None, error=None):
        self.queries, self.hits, self.error = [], hits if hits is not None else [], error

    async def search_exa(self, query, *, domain=None, count=5):
        self.queries.append(query)
        return treg.Reply(hits=list(self.hits), calls=[treg.Call("exa.web.search", 0, True, 5)], error=self.error)


def _hit(n, published="2 days ago"):
    return treg.Hit(f"https://www.news{n}.com/story-{n}", f"Story {n}", f"About story {n}", published)


def test_the_age_of_a_result_is_read_from_the_providers_date_words():
    today = NOW.date()
    assert trending.age_days("2 days ago", today) == 2 and trending.age_days("3 weeks ago", today) == 21
    assert trending.age_days("2026-11-20", today) == 7 and trending.age_days("Nov 3, 2026", today) == 24
    assert trending.age_days("sometime", today) is None and trending.age_days(None, today) is None


def test_a_typed_topic_is_one_search_and_no_topic_is_the_default_themes():
    assert trending.queries("AI agents", NOW) == ["latest news about AI agents November 2026"]
    assert len(trending.queries(None, NOW)) == 3 and all("November 2026" in q for q in trending.queries("  ", NOW))


async def test_a_click_lists_fresh_deduplicated_results_and_counts_its_searches(db_session):
    fake = FakeWeb(hits=[_hit(1), _hit(2, "4 months ago"), _hit(3, "2026-11-20")])
    out = await trending.find(db_session, None, NOW, client=fake)
    assert len(fake.queries) == 3 and out.searches == 3
    assert [i.title for i in out.items] == ["Story 1", "Story 3"]  # the stale one is dropped, and the same links from the other two searches are not listed again
    assert out.items[0].source == "news1.com" and out.calls_left_today == 47
    assert trending.used_today((await load_settings(db_session)).event_sweeps, NOW) == 3


async def test_the_daily_cap_limits_a_click_and_then_refuses_until_the_next_day(db_session):
    row = await load_settings(db_session)
    row.event_sweeps = {**(row.event_sweeps or {}), trending.KEY: {"day": "2026-11-27", "calls": 48}}
    await db_session.flush()
    out = await trending.find(db_session, None, NOW, client=FakeWeb(hits=[_hit(1)]))
    assert out.searches == 2 and "Only 2 of 3 searches ran" in (out.note or "") and out.calls_left_today == 0
    with pytest.raises(Conflict):
        await trending.find(db_session, "x", NOW, client=FakeWeb())
    tomorrow = datetime(2026, 11, 28, 9, 0)
    assert (await trending.find(db_session, "AI agents", tomorrow, client=FakeWeb(hits=[_hit(9)]))).calls_left_today == 49  # a new India day starts at zero


async def test_a_failed_search_is_said_in_words_and_a_missing_token_is_refused(db_session, monkeypatch):
    out = await trending.find(db_session, "AI agents", NOW, client=FakeWeb(error="Exa didn't answer"))
    assert out.items == [] and "Exa didn't answer" in (out.note or "")
    monkeypatch.setattr(trending.web, "client", lambda tags: None)
    with pytest.raises(Unprocessable):
        await trending.find(db_session, None, NOW)


async def test_only_a_planner_can_click_and_it_writes_nothing_else(api, db_session, monkeypatch):
    raghav, _ceo, _vinay, _harika, other = await _team(db_session)
    fake = FakeWeb(hits=[_hit(1)])
    monkeypatch.setattr(trending.web, "client", lambda tags: fake)
    assert (await api.post(f"{BASE}/trending", headers=other[1], json={"topic": "AI agents"})).status_code == 403
    got = await api.post(f"{BASE}/trending", headers=raghav[1], json={"topic": "AI agents"})
    assert got.status_code == 200 and got.json()["items"][0]["title"] == "Story 1" and got.json()["daily_cap"] == 50
