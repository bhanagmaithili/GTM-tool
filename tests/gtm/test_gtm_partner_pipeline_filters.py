"""Partner-type, platform and tier filters on the Partnerships pipeline; Sales' board is the same without them (Partnerships batch 2b, A8)."""
from __future__ import annotations

import json

from sqlalchemy import text

from gtm.platform import workspace
from tests.gtm.factories import bearer, insert_row, make_account, make_deal, make_user, token_for


async def _partner(db, name: str, domain: str, types: list[str], tier: str) -> str:
    company = await make_account(db, name=name, domain=domain)
    await insert_row(db, "company_workspace", company_id=company, workspace="partner", partner_types=json.dumps(types), platforms=json.dumps(["salesforce"]), tier=tier, motion="M3", source="test")
    return company


async def test_the_partner_pipeline_filters_by_the_partners_tags_and_sales_is_unchanged(api, db_session):
    me = await make_user(db_session, role="ceo", name="Rakesh", email="rakesh@beacon.li")
    await db_session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'partner_workspace', true)"), {"id": me})
    si = await _partner(db_session, "Northwind", "northwind-p.example", ["si"], "A")
    isv = await _partner(db_session, "Globex", "globex-p.example", ["isv"], "B")
    await make_deal(db_session, si, name="Northwind - Partnership", stage="p_identified", workspace="partner", assigned_to_id=None)
    await make_deal(db_session, isv, name="Globex - Partnership", stage="p_identified", workspace="partner", assigned_to_id=None)
    sales_company = await make_account(db_session, name="Acme", domain="acme-p.example")
    await make_deal(db_session, sales_company, name="Acme - Beacon", stage="demo_done", assigned_to_id=None)
    headers = bearer(token_for(me, "ceo"))
    partner = {**headers, workspace.HEADER: "partner"}

    def names(board) -> set[str]:
        return {card["name"] for card in board["items"]}

    everyone = (await api.get("/api/v2/deals", headers=partner)).json()
    only_si = (await api.get("/api/v2/deals?partner_type=si", headers=partner)).json()
    tier_b = (await api.get("/api/v2/deals?tier=B", headers=partner)).json()
    nobody = (await api.get("/api/v2/deals?partner_type=reseller", headers=partner)).json()
    sales = (await api.get("/api/v2/deals", headers=headers)).json()

    assert names(everyone) == {"Northwind - Partnership", "Globex - Partnership"}
    assert names(only_si) == {"Northwind - Partnership"} and names(tier_b) == {"Globex - Partnership"} and names(nobody) == set()
    assert names(sales) == {"Acme - Beacon"}
