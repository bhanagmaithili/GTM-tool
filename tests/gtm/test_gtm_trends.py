"""Google Trends for a slot's topic: a click makes two SerpApi searches on the CRM's own daily limit of 5; it says whether interest is rising or falling and lists related searches; a missing key, a used-up day and a refused key are said plainly. Nothing is written but the day's count."""
from __future__ import annotations

from datetime import datetime

import pytest

from gtm.integrations.serpapi import Reply, SerpApiError
from gtm.modules.content_plan import trends
from gtm.modules.sourcing.settings import load as load_settings
from gtm.platform.errors import Conflict, Unprocessable

NOW = datetime(2026, 12, 1, 9, 0)
RELATED = {"related_queries": {"rising": [{"query": "ai implementation agents", "value": "+250%"}, {"query": "go live automation", "value": "Breakout"}], "top": [{"query": "saas implementation", "value": "100"}]}}


def _series(values):
    return {"interest_over_time": {"timeline_data": [{"date": f"w{i}", "values": [{"query": "x", "extracted_value": v}]} for i, v in enumerate(values)]}}


class FakeSerp:
    def __init__(self, related=RELATED, series=None, fail=None):
        self.related, self.series, self.fail, self.asked = related, series if series is not None else _series([10] * 8 + [20] * 8), fail, []

    async def trends(self, query, data_type, **_):
        self.asked.append((query, data_type))
        if self.fail and data_type in self.fail:
            raise SerpApiError(401 if self.fail[data_type] == "key" else 500, "SerpApi rejected the API key." if self.fail[data_type] == "key" else "SerpApi returned an error.")
        return Reply(data=self.related if data_type == "RELATED_QUERIES" else self.series)


def test_the_last_weeks_are_read_against_the_weeks_before():
    assert trends.direction_of([10] * 8 + [20] * 8) == ("rising", 100)
    assert trends.direction_of([20] * 8 + [10] * 8) == ("falling", -50)
    assert trends.direction_of([50] * 8 + [52] * 8) == ("steady", 4)
    assert trends.direction_of([0] * 8 + [5] * 8) == ("rising", None)  # nothing before: rising, with no percentage to give
    assert trends.direction_of([1, 2, 3]) == (None, None)  # too little to say


async def test_a_click_says_the_direction_lists_related_searches_and_counts_two_on_its_own_limit(db_session):
    fake = FakeSerp()
    out = await trends.find(db_session, "  SaaS implementation ", NOW, client=fake)
    assert (out.direction, out.change_pct) == ("rising", 100)
    assert [(r.query, r.value) for r in out.rising] == [("ai implementation agents", "+250%"), ("go live automation", "Breakout")] and [r.query for r in out.top] == ["saas implementation"]
    assert out.searches == 2 and out.calls_left_today == 3 and out.daily_limit == 5
    assert fake.asked == [("SaaS implementation", "RELATED_QUERIES"), ("SaaS implementation", "TIMESERIES")]
    assert trends.used_today((await load_settings(db_session)).event_sweeps, NOW) == 2


async def test_the_day_is_used_up_after_two_clicks_and_starts_again_the_next_day(db_session):
    for _ in range(2):
        await trends.find(db_session, "x topic", NOW, client=FakeSerp())
    with pytest.raises(Conflict):
        await trends.find(db_session, "x topic", NOW, client=FakeSerp())  # 4 used, a click needs 2 and only 1 is left
    out = await trends.find(db_session, "x topic", datetime(2026, 12, 2, 9, 0), client=FakeSerp())
    assert out.calls_left_today == 3


async def test_a_topic_is_needed_and_a_missing_key_is_refused(db_session):
    with pytest.raises(Unprocessable):
        await trends.find(db_session, "  ", NOW, client=FakeSerp())
    with pytest.raises(Unprocessable) as raised:
        await trends.find(db_session, "x topic", NOW)
    assert "no SerpApi key is saved" in str(raised.value)


async def test_a_refused_key_stops_after_the_first_search_and_too_little_data_is_said(db_session):
    fake = FakeSerp(fail={"RELATED_QUERIES": "key"})
    out = await trends.find(db_session, "x topic", NOW, client=fake)
    assert out.searches == 1 and fake.asked == [("x topic", "RELATED_QUERIES")] and "rejected the API key" in (out.note or "") and out.direction is None
    thin = await trends.find(db_session, "y topic", NOW, client=FakeSerp(series=_series([1, 2])))
    assert thin.direction is None and "too little data" in (thin.note or "") and thin.rising
