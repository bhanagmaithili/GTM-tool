"""Questions over keywords: a click finds the long-tail questions asked about a topic (Exa: the open web, Reddit, Quora) on the shared daily cap; only results that read as questions are kept; the picked questions ride on the brief and reach the writer."""
from __future__ import annotations

from datetime import datetime

import pytest
from pydantic import ValidationError

from gtm.integrations import treg
from gtm.modules.content_plan import questions, trending
from gtm.modules.content_plan.schemas import SlotBrief
from gtm.modules.content_sequences import v2_longform
from gtm.modules.content_sequences.v2_common import Source
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.errors import Conflict, Unprocessable
from tests.gtm.test_gtm_content_plan_research import BASE, _team

NOW = datetime(2026, 11, 27, 9, 0)


class FakeWeb:
    def __init__(self, by_site):
        self.by_site, self.asked = by_site, []

    async def search_exa(self, query, *, domain=None, count=5):
        self.asked.append((query, domain))
        return treg.Reply(hits=list(self.by_site.get(domain, [])), calls=[treg.Call("exa.web.search", 0, True, 5)])


def _hit(title, n=1):
    return treg.Hit(f"https://www.site{n}.com/q{n}", title, "snippet", None)


def test_a_site_name_on_the_end_of_a_title_is_removed_and_only_questions_pass():
    assert questions.clean_title("How do you cut implementation time? : r/SaaS") == "How do you cut implementation time?"
    assert questions.clean_title("Why do implementations slip? - Quora") == "Why do implementations slip?"
    assert questions.looks_like_question("How to shorten onboarding for enterprise customers")
    assert questions.looks_like_question("Is there a tool for go-live tracking?")
    assert not questions.looks_like_question("Top 10 onboarding tools in 2026") and not questions.looks_like_question("Why?")


def test_three_searches_the_open_web_reddit_and_quora():
    got = questions.queries("SaaS implementation")
    assert got == [("questions people ask about SaaS implementation", None), ("SaaS implementation", "reddit.com"), ("SaaS implementation", "quora.com")]


async def test_a_click_keeps_the_questions_deduplicated_and_counts_three_searches_on_the_shared_cap(db_session):
    fake = FakeWeb({None: [_hit("How do you cut implementation time?", 1), _hit("Top 10 implementation tools", 2)], "reddit.com": [_hit("how do you cut implementation time? : r/SaaS", 3), _hit("Why do rollouts slip? : r/CustomerSuccess", 4)], "quora.com": []})
    out = await questions.find(db_session, "SaaS implementation", NOW, client=fake)
    assert [i.question for i in out.items] == ["How do you cut implementation time?", "Why do rollouts slip?"]  # the list-style title is not a question; the repeat from Reddit is dropped
    assert out.searches == 3 and out.calls_left_today == 47 and len(fake.asked) == 3
    assert trending.used_today((await load_settings(db_session)).event_sweeps, NOW) == 3  # the same counter Trending topics uses


async def test_a_topic_is_needed_the_cap_is_shared_and_a_missing_token_is_refused(db_session, monkeypatch):
    with pytest.raises(Unprocessable):
        await questions.find(db_session, "  ", NOW, client=FakeWeb({}))
    row = await load_settings(db_session)
    row.event_sweeps = {**(row.event_sweeps or {}), trending.KEY: {"day": "2026-11-27", "calls": 49}}
    await db_session.flush()
    out = await questions.find(db_session, "x topic", NOW, client=FakeWeb({}))
    assert out.searches == 1 and "Only 1 of 3 searches ran" in (out.note or "")
    with pytest.raises(Conflict):
        await questions.find(db_session, "x topic", NOW, client=FakeWeb({}))
    monkeypatch.setattr(questions.web, "client", lambda tags: None)
    row.event_sweeps = {**(row.event_sweeps or {}), trending.KEY: {"day": "2026-11-27", "calls": 0}}
    with pytest.raises(Unprocessable):
        await questions.find(db_session, "x topic", NOW)


def test_the_picked_questions_are_trimmed_limited_and_reach_the_writer_in_its_notes():
    assert SlotBrief(questions=["  How do we cut go-live time?  ", "", "How do we cut go-live time?"]).questions == ["How do we cut go-live time?"]
    with pytest.raises(ValidationError):
        SlotBrief(questions=["x" * 301])
    with pytest.raises(ValidationError):
        SlotBrief(questions=[f"Question {n}?" for n in range(21)])
    brief = v2_longform.brief_of(Source(channel="Blog articles", brief={"topic": "A topic", "questions": ["How do we cut go-live time?", "Why do rollouts slip?"]}))
    assert "Questions readers ask that this piece should answer: How do we cut go-live time? | Why do rollouts slip?" in brief["notes"]
    assert "notes" not in v2_longform.brief_of(Source(channel="Blog articles", brief={"topic": "A topic"}))


async def test_only_a_planner_can_click(api, db_session, monkeypatch):
    raghav, _ceo, _vinay, _harika, other = await _team(db_session)
    monkeypatch.setattr(questions.web, "client", lambda tags: FakeWeb({None: [_hit("How do we cut go-live time?")]}))
    assert (await api.post(f"{BASE}/questions", headers=other[1], json={"topic": "go-live"})).status_code == 403
    got = await api.post(f"{BASE}/questions", headers=raghav[1], json={"topic": "go-live"})
    assert got.status_code == 200 and got.json()["items"][0]["question"] == "How do we cut go-live time?"
