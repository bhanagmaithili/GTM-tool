"""⌘K search in Partnerships finds Partnerships records only; Sales' search is as it was (Partnerships, 7 Nov)."""
from __future__ import annotations

from types import SimpleNamespace

from app.api.v1.endpoints import global_search as search
from gtm.platform import workspace
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import insert_row, make_account, make_prospect, make_user


async def _scene(db):
    admin = await make_user(db, role="ceo", name="Rakesh", email="rakesh@beacon.li")
    ae = await make_user(db, role="ae", email="ae-s@beacon.test")
    sales = await make_account(db, name="Zenith Sales Co", domain="zenith-sales.example", assigned_to_id=ae)
    partner = await make_account(db, name="Zenith Partner Co", domain="zenith-partner.example")
    await insert_row(db, "company_workspace", company_id=partner, workspace="partner", partner_types="[]", platforms="[]", tier="A", motion="M3", source="test")
    await make_prospect(db, sales, first_name="Zed", last_name="Salesman", email="zed@zenith-sales.example", assigned_to_id=ae)
    await make_prospect(db, partner, first_name="Zoe", last_name="Partnerman", email="zoe@zenith-partner.example")
    now = utc_now_naive()
    for title, ws, company in (("Zenith sales follow-up", "sales", sales), ("Zenith partner follow-up", "partner", partner)):
        await insert_row(db, "tasks", title=title, entity_type="company", entity_id=company, status="pending", workspace=ws, assigned_to_id=admin, created_by_id=admin, created_at=now, updated_at=now)
    return admin


async def _titles(db, admin, q: str) -> dict[str, set[str]]:
    response = await search.global_search(session=db, current_user=SimpleNamespace(id=admin, role="admin", is_admin=True), q=q)
    return {section.key: {item.title for item in section.items} for section in response.sections}


async def test_partnerships_search_returns_partnerships_records_only_and_sales_sees_its_own_as_before(db_session):
    admin = await _scene(db_session)
    await db_session.commit()

    in_sales = await _titles(db_session, admin, "Zenith")
    assert "Zenith Sales Co" in in_sales["companies"]
    assert "Zenith Partner Co" not in in_sales["companies"]  # partner-only accounts stay out of Sales, as before
    assert {"Zenith sales follow-up", "Zenith partner follow-up"} <= in_sales["tasks"]  # Sales is not scoped now

    workspace.scope(db_session, workspace.PARTNER)
    in_partner = await _titles(db_session, admin, "Zenith")
    assert in_partner["companies"] == {"Zenith Partner Co"}
    assert in_partner["contacts"] == {"Zoe Partnerman"}
    assert in_partner["tasks"] == {"Zenith partner follow-up"}
