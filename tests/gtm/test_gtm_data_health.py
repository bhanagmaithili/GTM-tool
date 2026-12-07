"""Data health: of the last week's leads, how many paid-channel leads miss the click ID or the UTMs; other channels are not judged; tests, partnership leads and old leads are left out."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta

from gtm.modules.intake import data_health
from gtm.modules.intake.models import InboundLeadRecord as Lead

NOW = datetime(2026, 12, 1, 12, tzinfo=UTC)


def _lead(n: int, attribution: dict, *, days_ago: int = 1, **more) -> Lead:
    return Lead(source="api", email=f"d{n}@x.example", attribution=attribution, received_at=NOW - timedelta(days=days_ago), **more)


async def test_paid_leads_are_counted_without_click_id_and_without_utms(db_session):
    db_session.add_all([
        _lead(1, {"gclid": "a", "utm_source": "google", "utm_medium": "cpc", "utm_campaign": "x"}),
        _lead(2, {"utm_source": "google", "utm_medium": "cpc", "utm_campaign": "x"}),  # placed by UTMs, no click ID
        _lead(3, {"gclid": "b"}),  # placed by click ID, no UTMs
        _lead(4, {"referrer_url": "https://www.google.com/"}),  # organic search: not judged
        _lead(5, {}),  # nothing to go on and not a form: not placed
        _lead(6, {"gclid": "c"}, is_test=True),
        _lead(7, {"gclid": "d"}, side="partnership"),
        _lead(8, {"gclid": "e"}, days_ago=30),
    ])
    await db_session.flush()
    got = await data_health.report(db_session, now=NOW)
    rows = {r.channel: r for r in got.channels}
    assert got.total == 5
    google = rows["Google Ads"]
    assert (google.leads, google.without_click_id, google.without_utms) == (3, 1, 1)
    assert rows["Google"].without_click_id is None and rows["Google"].without_utms is None
    assert rows["Not placed"].leads == 1
    assert [r.channel for r in got.channels][0] == "Google Ads"  # paid first
    titles = [f.title for f in got.to_fix]
    assert "No click ID on 1 Google Ads leads this week" in titles and "No UTMs on 1 Google Ads leads this week" in titles
    assert "1 leads have no channel" in titles
