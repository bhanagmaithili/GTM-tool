"""Who shows up for a topic: a click makes two searches (Google, Exa) on the shared daily cap, marks each page Beacon, a tracked competitor or other, and lists the AI answers audit's open gaps that read like the topic. Nothing is written but the day's count."""
from __future__ import annotations

from datetime import date, datetime

import pytest

from gtm.integrations import treg
from gtm.modules.competitor_claims.models import CompetitorClaimRecord as Claim
from gtm.modules.content_plan import trending, who_shows_up
from gtm.modules.marketing_plan.audit_models import AuditRecord, FindingRecord
from gtm.modules.marketing_plan.audits_in_ai_answers import Competitor
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.errors import Conflict, Unprocessable

NOW = datetime(2026, 12, 1, 9, 0)
RIVALS = [Competitor("Rocketlane", "rocketlane.com"), Competitor("Onboardly")]


class FakeWeb:
    def __init__(self, google, exa):
        self.google, self.exa, self.asked = google, exa, []

    async def search(self, query, *, recent=False):
        self.asked.append(("google", query))
        return treg.Reply(hits=list(self.google), calls=[treg.Call("serper.web.search", 0, True, 1)])

    async def search_exa(self, query, *, domain=None, count=5):
        self.asked.append(("exa", query))
        return treg.Reply(hits=list(self.exa), calls=[treg.Call("exa.web.search", 0, True, 5)])


def _hit(url, title="A page"):
    return treg.Hit(url, title, "snippet", None)


def test_a_page_is_beacon_a_tracked_competitor_by_address_or_by_name_or_another_site():
    assert who_shows_up.classify("https://www.beacon.li/blog/x", RIVALS) == ("beacon", None)
    assert who_shows_up.classify("https://blog.rocketlane.com/guide", RIVALS) == ("competitor", "Rocketlane")
    assert who_shows_up.classify("https://www.onboardly.io/pricing", RIVALS) == ("competitor", "Onboardly")  # named only: matched on the site's name
    assert who_shows_up.classify("https://gartner.com/report", RIVALS) == ("other", None)
    assert who_shows_up.classify("https://notrocketlane.com/x", [Competitor("Rocketlane", "rocketlane.com")]) == ("other", None)  # an address matches the site or its subdomains only


def test_a_gap_reads_like_the_topic_when_it_shares_its_main_words():
    assert who_shows_up.reads_like("SaaS implementation automation", "What is the best SaaS implementation automation tool?")
    assert not who_shows_up.reads_like("SaaS implementation automation", "How do I cut cloud costs?")
    assert who_shows_up.reads_like("orchestration", "What is AI orchestration?")  # a one-word topic needs that one word
    assert not who_shows_up.reads_like("the and", "anything at all")


async def test_a_click_marks_each_page_lists_matching_gaps_and_counts_two_searches_on_the_shared_cap(db_session):
    db_session.add(Claim(competitor="Rocketlane", claim="x", seen_on=date(2026, 11, 1), expires_on=date(2027, 5, 1), status="approved"))
    audit = AuditRecord(key="ai_answers", name="AI answers")
    db_session.add(audit)
    await db_session.flush()
    db_session.add_all([
        FindingRecord(audit_id=audit.id, fingerprint="a", title="What is the best SaaS implementation automation tool?", detail="Engine: ChatGPT. Cited instead: Rocketlane, Onboardly.", status="open"),
        FindingRecord(audit_id=audit.id, fingerprint="b", title="How do I cut cloud costs?", detail="Engine: Claude. Cited instead: X.", status="open"),
        FindingRecord(audit_id=audit.id, fingerprint="c", title="Best SaaS implementation automation platforms?", detail="Engine: Claude. Cited instead: Y.", status="fixed"),
    ])
    await db_session.flush()
    fake = FakeWeb([_hit("https://rocketlane.com/blog/a", "Rocketlane guide"), _hit("https://beacon.li/blog/b"), _hit("https://gartner.com/c")], [_hit("https://beacon.li/blog/b"), _hit("https://tsia.com/d"), _hit("ftp://bad.example/e")])
    out = await who_shows_up.find(db_session, "  SaaS implementation automation ", NOW, client=fake)
    assert [(i.site, i.kind, i.competitor) for i in out.items] == [("rocketlane.com", "competitor", "Rocketlane"), ("beacon.li", "beacon", None), ("gartner.com", "other", None), ("tsia.com", "other", None)]  # the repeat and the non-web address are dropped
    assert out.beacon_found is True
    assert [(g.engine, g.cited_instead) for g in out.ai_gaps] == [("ChatGPT", ["Rocketlane", "Onboardly"])]  # only the open one that reads like the topic
    assert out.searches == 2 and out.calls_left_today == 48 and [k for k, _ in fake.asked] == ["google", "exa"]
    assert trending.used_today((await load_settings(db_session)).event_sweeps, NOW) == 2  # the same counter Trending topics and Questions use


async def test_beacon_not_found_and_no_competitors_are_said_plainly(db_session):
    out = await who_shows_up.find(db_session, "AI orchestration", NOW, client=FakeWeb([_hit("https://gartner.com/c")], []))
    assert out.beacon_found is False and out.ai_gaps == []
    assert "No competitors are set" in (out.note or "")


async def test_a_topic_is_needed_the_cap_is_shared_and_a_missing_token_is_refused(db_session, monkeypatch):
    with pytest.raises(Unprocessable):
        await who_shows_up.find(db_session, "  ", NOW, client=FakeWeb([], []))
    row = await load_settings(db_session)
    row.event_sweeps = {**(row.event_sweeps or {}), trending.KEY: {"day": "2026-12-01", "calls": 50}}
    await db_session.flush()
    with pytest.raises(Conflict):
        await who_shows_up.find(db_session, "x topic", NOW, client=FakeWeb([], []))
    monkeypatch.setattr(who_shows_up.web, "client", lambda tags: None)
    row.event_sweeps = {}
    await db_session.flush()
    with pytest.raises(Unprocessable):
        await who_shows_up.find(db_session, "x topic", NOW)
