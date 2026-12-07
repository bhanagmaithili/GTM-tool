"""The Monday check (Data health > Feedback): per platform what was built, sent, failed or left waiting, the platform's conversions beside the CRM's MQLs, budget changes approved against done, and the pushes to sales. Gaps say plainly what to look at. Read only."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal

from gtm.modules.marketing_ads.models import AdExportRecord
from gtm.modules.marketing_budget.models import BudgetRequestRecord as Request
from gtm.modules.platform_sends import feedback
from gtm.modules.platform_sends.models import PlatformEventRecord as Event
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_lead_scoring import NOW, _lead
from tests.gtm.test_gtm_marketing_control import _person

BASE = "/api/v2/platform-sends"


def test_the_week_is_the_indian_week_and_the_last_full_one_by_default():
    first, last, start, end = feedback.week_of(date(2026, 12, 7))  # a Monday: the week before is the one to check
    assert (str(first), str(last)) == ("2026-11-30", "2026-12-06") and start == datetime(2026, 11, 29, 18, 30) and end == datetime(2026, 12, 6, 18, 30)
    assert str(feedback.week_of(date(2026, 12, 7), date(2026, 12, 2))[0]) == "2026-11-30"  # any day of a week gives its Monday


async def test_data_health_and_the_feedback_are_read_by_everyone_in_marketing_and_nobody_else(api, db_session):
    _, harika = await _person(db_session, "marketing", name="Harika")
    rep = bearer(token_for(await make_user(db_session, role="ae"), "ae"))  # a rep has no Marketing workspace
    assert (await api.get("/api/v2/intake/leads/data-health", headers=harika)).status_code == 200
    assert (await api.get(f"{BASE}/feedback", headers=harika)).status_code == 200
    assert (await api.get("/api/v2/intake/leads/data-health", headers=rep)).status_code == 403
    assert (await api.get(f"{BASE}/feedback", headers=rep)).status_code == 403
    assert (await api.get(f"{BASE}/feedback", params={"week": "nonsense"}, headers=harika)).status_code == 422


async def test_the_feedback_counts_the_week_and_names_each_gap(api, db_session):
    _, harika = await _person(db_session, "marketing", name="Harika")
    lead = await _lead(db_session, company="Feedco")
    stale = NOW - timedelta(days=5)
    db_session.add_all([
        Event(id=uuid.uuid4(), lead_id=lead.id, platform="google_ads", stage="mql", event_time=NOW, value=Decimal("100"), identifier_kind="click_id", identifier="x", status="failed", reason="Platform not connected", batch_date=NOW.date(), created_at=stale),
        Event(id=uuid.uuid4(), lead_id=lead.id, platform="linkedin", stage="mql", event_time=NOW, value=Decimal("100"), identifier_kind="click_id", identifier="y", status="pending", batch_date=NOW.date(), created_at=stale),
        AdExportRecord(id=uuid.uuid4(), platform="reddit", file_name="r.csv", rows=[{"date": "2026-12-01", "campaign": "R", "spend": "50", "currency": "USD", "impressions": 10, "clicks": 5, "conversions": 4}], totals={}, status="stored", created_at=NOW),
        Request(id=uuid.uuid4(), channel="Google Ads", month="2026-12", from_amount=Decimal(1), to_amount=Decimal(2), reason="r", status="ready_to_do", created_at=stale, decided_at=NOW - timedelta(days=4)),
    ])
    await db_session.commit()
    got = (await api.get(f"{BASE}/feedback", params={"week": "2026-12-02"}, headers=harika)).json()
    assert got["week_start"] == "2026-11-30" and got["week_end"] == "2026-12-06"
    by = {p["key"]: p for p in got["platforms"]}
    assert (by["google_ads"]["failed"], by["google_ads"]["crm_mqls"], by["google_ads"]["accepted"]) == (1, 1, None)  # the platform has not said what it accepted: blank, not zero
    assert by["linkedin"]["waiting"] == 1
    assert Decimal(by["reddit"]["platform_conversions"]) == 4 and by["reddit"]["crm_mqls"] == 0
    titles = [g["title"] for g in got["gaps"]]
    assert "Google Ads: 1 event failed" in titles and "LinkedIn Ads: 1 event waiting more than 2 days" in titles
    assert "Reddit Ads: reports 4 conversions, the CRM has 0 MQLs from it" in titles
    assert any(t.startswith("Budget change not done: Google Ads") for t in titles) and got["budget"]["not_done"] == 1
