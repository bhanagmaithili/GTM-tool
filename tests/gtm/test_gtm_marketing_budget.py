"""Ask 15: ad spend against each campaign's cap, and budget moves that an admin approves. Marketing roles read and propose; others see nothing."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from gtm.modules.marketing_ads.models import AdExportRecord
from tests.gtm.factories import bearer, make_user, token_for

CAMPAIGNS, SPEND, MOVES = "/api/v2/marketing/campaigns", "/api/v2/marketing/campaigns-spend", "/api/v2/marketing/budget-moves"
NOW = datetime.now(UTC)


async def _who(db_session, role):
    user = await make_user(db_session, role=role)
    return user, bearer(token_for(user, role))


def _row(campaign, day, spend, currency="USD"):
    return {"line": 1, "campaign": campaign, "campaign_id": None, "date": day, "date_end": None, "currency": currency, "spend": spend, "impressions": 1, "clicks": 1, "conversions": 0}


async def _export(db_session, rows, at, platform="linkedin"):
    db_session.add(AdExportRecord(id=uuid.uuid4(), platform=platform, file_name="x.csv", rows=rows, totals={}, status="stored", created_at=at))
    await db_session.commit()


async def _campaign(api, h, **body):
    made = await api.post(CAMPAIGNS, json=body, headers=h)
    assert made.status_code == 201
    return made.json()


async def test_spend_is_read_against_each_cap_in_its_own_currency_and_newer_exports_win(api, db_session):
    _, mkt = await _who(db_session, "marketing")
    big = await _campaign(api, mkt, name="Big Book launch", campaign_key="big-book", budget_cap="1000", currency="USD", starts_on="2026-11-01", ends_on="2026-11-30")
    quiet = await _campaign(api, mkt, name="Quiet one", budget_cap="500", currency="USD")
    uk = await _campaign(api, mkt, name="UK push", budget_cap="300", currency="GBP")
    await _export(db_session, [_row("Big Book LinkedIn", "2026-11-01", "300.00"), _row("Elsewhere", "2026-11-01", "99")], NOW - timedelta(days=3))
    await _export(db_session, [_row("Big Book LinkedIn", "2026-11-01", "400.50"), _row("Big Book LinkedIn", "2026-11-02", "100"), _row("Big Book LinkedIn", "2026-11-02", "70", "GBP"), _row("Big Book LinkedIn", "2026-12-05", "999")], NOW - timedelta(days=1))
    await _export(db_session, [_row("uk push reddit", "2026-11-03", "50", "USD")], NOW, platform="reddit")

    got = {r["name"]: r for r in (await api.get(SPEND, headers=mkt)).json()["items"]}
    b = got["Big Book launch"]
    assert (b["spent"], b["remaining"], b["percent_used"], b["over_cap"], b["matched_rows"], b["other_currencies"], b["latest_export_to"]) == ("500.50", "499.50", 50.0, False, 3, ["GBP"], "2026-11-02")  # the December row is outside its dates; the older 300 is replaced by 400.50
    assert (got["Quiet one"]["spent"], got["Quiet one"]["remaining"], got["Quiet one"]["matched_rows"]) == (None, None, 0)
    assert (got["UK push"]["spent"], got["UK push"]["other_currencies"], got["UK push"]["remaining"]) == (None, ["USD"], None)  # only USD rows: never added into a GBP cap
    assert big["id"] and quiet["id"] and uk["id"]


async def test_a_move_is_proposed_by_marketing_and_approved_by_an_admin_who_changes_both_caps(api, db_session):
    _, mkt = await _who(db_session, "marketing")
    _, admin = await _who(db_session, "admin")
    a = await _campaign(api, mkt, name="Alpha", budget_cap="1000", currency="USD")
    b = await _campaign(api, mkt, name="Beta", budget_cap="500", currency="USD")
    g = await _campaign(api, mkt, name="Gamma", budget_cap="500", currency="GBP")
    n = await _campaign(api, mkt, name="No cap", currency="USD")

    assert (await api.post(MOVES, json={"from_campaign_id": a["id"], "to_campaign_id": a["id"], "amount": "10"}, headers=mkt)).status_code == 422
    assert (await api.post(MOVES, json={"from_campaign_id": a["id"], "to_campaign_id": g["id"], "amount": "10"}, headers=mkt)).status_code == 422  # currencies differ
    assert (await api.post(MOVES, json={"from_campaign_id": a["id"], "to_campaign_id": b["id"], "amount": "0"}, headers=mkt)).status_code == 422
    move = (await api.post(MOVES, json={"from_campaign_id": a["id"], "to_campaign_id": b["id"], "amount": "200", "reason": "Beta converts better"}, headers=mkt)).json()
    assert (move["status"], move["from_name"], move["to_name"], move["currency"]) == ("proposed", "Alpha", "Beta", "USD")

    assert (await api.post(f"{MOVES}/{move['id']}/approve", headers=mkt)).status_code == 403  # marketing proposes, an admin approves
    assert (await api.post(f"{MOVES}/{move['id']}/approve", headers=admin)).json()["status"] == "approved"
    after = {c["name"]: float(c["budget_cap"]) for c in (await api.get(CAMPAIGNS, headers=mkt)).json()["items"] if c["budget_cap"] is not None}
    assert (after["Alpha"], after["Beta"]) == (800, 700)
    assert (await api.post(f"{MOVES}/{move['id']}/approve", headers=admin)).status_code == 409  # once

    too_big = (await api.post(MOVES, json={"from_campaign_id": a["id"], "to_campaign_id": b["id"], "amount": "900"}, headers=mkt)).json()
    assert (await api.post(f"{MOVES}/{too_big['id']}/approve", headers=admin)).status_code == 422
    nocap = (await api.post(MOVES, json={"from_campaign_id": a["id"], "to_campaign_id": n["id"], "amount": "5"}, headers=mkt)).json()
    assert (await api.post(f"{MOVES}/{nocap['id']}/approve", headers=admin)).status_code == 422  # both caps needed
    assert (await api.post(f"{MOVES}/{nocap['id']}/drop", headers=mkt)).json()["status"] == "dropped"
    assert [m["status"] for m in (await api.get(MOVES, headers=mkt)).json()["items"]].count("proposed") == 1


async def test_a_move_cannot_cut_a_cap_below_what_is_already_spent(api, db_session):
    _, mkt = await _who(db_session, "marketing")
    _, admin = await _who(db_session, "admin")
    a = await _campaign(api, mkt, name="Spent a lot", campaign_key="spent-a-lot", budget_cap="1000", currency="USD")
    b = await _campaign(api, mkt, name="Other", budget_cap="100", currency="USD")
    await _export(db_session, [_row("spent-a-lot li", "2026-11-01", "900")], NOW)
    move = (await api.post(MOVES, json={"from_campaign_id": a["id"], "to_campaign_id": b["id"], "amount": "200"}, headers=mkt)).json()
    assert (await api.post(f"{MOVES}/{move['id']}/approve", headers=admin)).status_code == 422


async def test_spend_and_moves_are_for_marketing_and_admins_only(api, db_session):
    for role in ("ae", "sdr", "finance"):
        _, tok = await _who(db_session, role)
        assert (await api.get(SPEND, headers=tok)).status_code == 403
        assert (await api.get(MOVES, headers=tok)).status_code == 403
        assert (await api.post(MOVES, json={"from_campaign_id": str(uuid.uuid4()), "to_campaign_id": str(uuid.uuid4()), "amount": "1"}, headers=tok)).status_code == 403
    assert (await api.get(SPEND)).status_code == 401
