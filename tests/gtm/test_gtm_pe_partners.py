"""PE operating partners (lane 2 row 33): the partner list, the touch log, the months-since read, archive; Marketing only. Nothing is sent."""
from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import select, text

from gtm.modules.pe_partners.models import PePartnerRecord as Partner
from gtm.platform import workspace
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, make_account, make_user, token_for

MARKETING = {workspace.HEADER: "marketing"}
URL = "/api/v2/marketing/pe-partners"
ROW = {"firm": "Vista Equity", "name": "Jane Doe"}


async def _marketer(session, role="marketing"):
    user = await make_user(session, role=role)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


async def test_a_partner_is_added_by_a_person_with_no_owner_unless_named_and_can_link_an_account(api, db_session):
    me, mine = await _marketer(db_session)
    assert (await api.get(URL, headers=mine)).json() == []  # nothing is seeded
    made = await api.post(URL, headers=mine, json={**ROW, "firm": "  Vista   Equity "})
    assert made.status_code == 201, made.text
    row = made.json()
    assert row["firm"] == "Vista Equity" and row["owner"] is None and row["status"] == "active" and row["touches"] == 0
    assert row["last_touched_on"] is None and row["months_since"] is None and row["due"] is True  # never touched: due, as a read only
    account = await make_account(db_session, name="Vista Portfolio Co")
    linked = (await api.patch(f"{URL}/{row['id']}", headers=mine, json={"company_id": str(account), "owner_id": str(me), "notes": "Met at SaaStr"})).json()
    assert linked["account"]["name"] == "Vista Portfolio Co" and linked["owner"]["id"] == str(me) and linked["notes"] == "Met at SaaStr"
    assert (await api.post(URL, headers=mine, json={**ROW, "name": "  "})).status_code == 422
    assert (await api.post(URL, headers=mine, json={**ROW, "owner_id": str(uuid.uuid4())})).status_code == 404
    assert (await api.post(URL, headers=mine, json={**ROW, "company_id": str(uuid.uuid4())})).status_code == 404
    assert (await api.patch(f"{URL}/{uuid.uuid4()}", headers=mine, json={"notes": "x"})).status_code == 404


async def test_a_touch_sets_last_touched_and_months_since_and_due_follows_the_month(api, db_session):
    me, mine = await _marketer(db_session)
    row = (await api.post(URL, headers=mine, json=ROW)).json()
    today = utc_now_naive().date()
    fresh = await api.post(f"{URL}/{row['id']}/touches", headers=mine, json={"note": "Coffee, asked for two intros"})
    assert fresh.status_code == 201 and fresh.json()["touched_on"] == today.isoformat() and fresh.json()["by"]["id"] == str(me)
    after = (await api.get(URL, headers=mine)).json()[0]
    assert (after["touches"], after["last_touched_on"], after["months_since"], after["due"]) == (1, today.isoformat(), 0, False)

    old = await api.post(f"{URL}/{row['id']}/touches", headers=mine, json={"touched_on": (today - timedelta(days=75)).isoformat(), "note": "Intro email"})
    assert old.status_code == 201
    log = (await api.get(f"{URL}/{row['id']}/touches", headers=mine)).json()
    assert [t["note"] for t in log] == ["Coffee, asked for two intros", "Intro email"]  # newest day first
    assert (await api.post(f"{URL}/{row['id']}/touches", headers=mine, json={"touched_on": (today + timedelta(days=1)).isoformat()})).status_code == 422

    other = (await api.post(URL, headers=mine, json={"firm": "Thoma Bravo", "name": "Sam Roe"})).json()
    await api.post(f"{URL}/{other['id']}/touches", headers=mine, json={"touched_on": (today - timedelta(days=75)).isoformat()})
    shown = {p["name"]: p for p in (await api.get(URL, headers=mine)).json()}
    assert shown["Sam Roe"]["months_since"] >= 2 and shown["Sam Roe"]["due"] is True and shown["Jane Doe"]["due"] is False
    assert [p["name"] for p in (await api.get(f"{URL}?due_only=true", headers=mine)).json()] == ["Sam Roe"]
    paused = (await api.patch(f"{URL}/{other['id']}", headers=mine, json={"status": "paused"})).json()
    assert paused["due"] is False  # only active partners are due


async def test_archiving_hides_a_partner_and_keeps_its_touches(api, db_session):
    _, mine = await _marketer(db_session)
    row = (await api.post(URL, headers=mine, json=ROW)).json()
    await api.post(f"{URL}/{row['id']}/touches", headers=mine, json={"note": "kept"})
    assert (await api.patch(f"{URL}/{row['id']}", headers=mine, json={"archived": True})).json()["archived"] is True
    assert (await api.get(URL, headers=mine)).json() == []
    assert len((await api.get(f"{URL}?include_archived=true", headers=mine)).json()) == 1
    assert len((await api.get(f"{URL}/{row['id']}/touches", headers=mine)).json()) == 1
    assert (await api.patch(f"{URL}/{row['id']}", headers=mine, json={"archived": False})).json()["archived"] is False


async def test_only_marketing_reaches_pe_partners_under_any_workspace_header(api, db_session):
    _, mine = await _marketer(db_session)
    row = (await api.post(URL, headers=mine, json=ROW)).json()
    calls = [("get", URL, None), ("post", URL, ROW), ("patch", f"{URL}/{row['id']}", {"notes": "x"}), ("get", f"{URL}/{row['id']}/touches", None), ("post", f"{URL}/{row['id']}/touches", {"note": "x"})]
    for role in ("ae", "sdr", "partnerships", "viewer"):
        user = await make_user(db_session, role=role)
        for header in ({}, MARKETING, {workspace.HEADER: "partner"}):
            headers = {**bearer(token_for(user, role)), **header}
            for method, path, body in calls:
                response = await getattr(api, method)(path, headers=headers, **({"json": body} if body is not None else {}))
                assert response.status_code == 403, (role, header, method, path, response.status_code)
    assert (await db_session.scalar(select(Partner.notes).where(Partner.id == uuid.UUID(row["id"])))) is None
