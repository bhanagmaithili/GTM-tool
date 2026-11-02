"""The money band says what the numbers on the row say, and a possible duplicate can be answered from the row."""
from __future__ import annotations

import uuid
from datetime import datetime

import pytest

from gtm.modules.sourcing.derive import BELOW_BAND, FUNDING_BAND, REVENUE_BAND, money_band, sources_disagree
from gtm.modules.sourcing.models import SourcingAccountRecord
from tests.gtm.factories import bearer, make_account, make_user, token_for

NOW = datetime(2026, 11, 1)


@pytest.mark.parametrize(
    ("revenue", "funding", "told", "band"),
    [
        (60_000_000, None, "Funding ≥ $50M", REVENUE_BAND),
        (46_600_000, None, "Revenue ≥ $50M", BELOW_BAND),
        (12_000_000, 95_000_000, "Funding ≥ $50M", FUNDING_BAND),
        (12_000_000, 20_000_000, "Funding ≥ $50M", BELOW_BAND),
        (None, None, "Revenue ≥ $50M", "Revenue ≥ $50M"),
        (None, None, None, None),
        (12_000_000, None, "ARR ≥ $20M", "ARR ≥ $20M"),
    ],
)
def test_the_band_follows_the_numbers(revenue, funding, told, band):
    assert money_band(revenue, funding, told) == band


def test_sources_a_quarter_apart_disagree():
    assert sources_disagree([{"value": "$100M"}, {"value": "$60M"}])
    assert not sources_disagree([{"value": "$100M"}, {"value": "$90M"}])
    assert not sources_disagree([{"value": "$100M"}])
    assert not sources_disagree(None)


async def _row(session, **columns):
    row = SourcingAccountRecord(id=uuid.uuid4(), section="sales", motion="M1", domain=f"{uuid.uuid4().hex[:6]}.example", company_name="Initech", status="pending_review", created_at=NOW, updated_at=NOW, **columns)
    session.add(row)
    await session.flush()
    return row


async def test_rows_and_the_filter_use_the_same_band(db_session, api):
    admin = await make_user(db_session, role="admin")
    await _row(db_session, money_band=REVENUE_BAND, revenue_best_usd=46_600_000)
    await _row(db_session, money_band=FUNDING_BAND, revenue_best_usd=12_000_000, funding_total_usd=95_000_000)
    await db_session.commit()
    headers = bearer(token_for(admin, "admin"))
    below = (await api.get("/api/v2/sourcing/queue", params={"section": "sales", "money_band": BELOW_BAND}, headers=headers)).json()
    assert [item["revenue_best_usd"] for item in below["items"]] == [46_600_000] and below["items"][0]["money_bar_met"] is False
    funded = (await api.get("/api/v2/sourcing/queue", params={"section": "sales", "money_band": FUNDING_BAND}, headers=headers)).json()
    assert [item["funding_total_usd"] for item in funded["items"]] == [95_000_000] and funded["items"][0]["money_band"] == FUNDING_BAND
    assert REVENUE_BAND not in (await api.get("/api/v2/sourcing/queue/facets", params={"section": "sales"}, headers=headers)).json()["money_bands"]


async def test_a_possible_duplicate_says_whose_it_is_and_can_be_settled(db_session, api):
    admin = await make_user(db_session, role="admin", name="Alex Rep")
    account = await make_account(db_session, name="Initech Corp", domain="initech.example", assigned_to_id=admin)
    merged = (await _row(db_session, possible_duplicate=True, duplicate_of_id=account, duplicate_of_name="Initech Corp")).id
    cleared = (await _row(db_session, possible_duplicate=True, duplicate_of_id=account, duplicate_of_name="Initech Corp")).id
    await db_session.commit()
    headers = bearer(token_for(admin, "admin"))
    items = (await api.get("/api/v2/sourcing/queue", params={"section": "sales"}, headers=headers)).json()["items"]
    assert {item["duplicate_owner"] for item in items} == {"Alex Rep"}

    assert (await api.post(f"/api/v2/sourcing/queue/{cleared}/not-duplicate", headers=headers)).json()["changed"] == 1
    assert (await api.post(f"/api/v2/sourcing/queue/{merged}/merge-duplicate", headers=headers)).json()["changed"] == 1
    db_session.expire_all()
    assert (await db_session.get(SourcingAccountRecord, cleared)).possible_duplicate is False
    gone = await db_session.get(SourcingAccountRecord, merged)
    assert (gone.status, gone.ignore_reason, gone.company_id) == ("ignored", "duplicate", account)
