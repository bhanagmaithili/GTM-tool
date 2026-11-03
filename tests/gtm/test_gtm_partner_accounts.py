"""Partner accounts (spec 46.4, 46.4a): Partnerships' tags, who edits them, and a company's own row in Partnerships."""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from gtm.modules.accounts import partner_vocabulary
from gtm.platform.picklists import defaults, registered
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, make_account, make_deal, make_user, token_for

FIELDS = ("partner_type", "source", "platforms", "motion", "tier")


async def _person(session, role="ae", *, partner=False) -> tuple[uuid.UUID, dict[str, str]]:
    user_id = await make_user(session, role=role)
    if partner:
        await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'partner_workspace', true)"), {"id": user_id})
    return user_id, bearer(token_for(user_id, role))


def test_the_tags_are_seeded_as_the_spec_lists_them():
    assert all(("partner", field) in registered() for field in FIELDS)
    assert [option.value for option in defaults("partner", "partner_type")] == ["Hyperscaler", "GSI", "BSI", "ISV", "Solution partner"]
    assert [option.value for option in defaults("partner", "motion")] == ["M3", "M5", "Not decided"] and [option.value for option in defaults("partner", "tier")] == ["A", "B", "C"]
    assert "Outbound (Beacon sourced)" in [option.value for option in defaults("partner", "source")] and partner_vocabulary.PARTNER_ROLES == ("sourced", "influenced", "co_sell")


async def test_anyone_in_partnerships_edits_the_tags_and_only_admins_reset_them(api, db_session):
    _, partner = await _person(db_session, "ae", partner=True)
    _, rep = await _person(db_session, "ae")
    _, admin = await _person(db_session, "admin")
    listed = {(item["entity"], item["field"]): item for item in (await api.get("/api/v2/settings/fields", headers=partner)).json()}
    assert listed[("partner", "tier")]["edit_capability"] == "partner_workspace"
    tiers = [*listed[("partner", "tier")]["options"], {"value": "", "label": "D"}]
    assert (await api.put("/api/v2/settings/fields/partner/tier", json={"options": tiers}, headers=rep)).status_code == 403
    saved = await api.put("/api/v2/settings/fields/partner/tier", json={"options": tiers}, headers=partner)
    assert saved.status_code == 200 and [option["label"] for option in saved.json()["options"]] == ["A", "B", "C", "D"]
    assert (await api.delete("/api/v2/settings/fields/partner/tier", headers=partner)).status_code == 403
    assert (await api.delete("/api/v2/settings/fields/partner/tier", headers=admin)).status_code == 200
    # A sales field stays with admins, whoever holds Partnerships.
    sources = (await api.get("/api/v2/settings/fields", headers=partner)).json()
    deal_source = next(item for item in sources if (item["entity"], item["field"]) == ("deal", "source"))
    assert (await api.put("/api/v2/settings/fields/deal/source", json={"options": deal_source["options"]}, headers=partner)).status_code == 403


async def test_a_company_has_one_row_per_workspace_and_never_one_for_sales(db_session):
    account = await make_account(db_session, name="Westernacher", domain=f"w{uuid.uuid4().hex[:6]}.com")
    now = utc_now_naive()
    insert = text("INSERT INTO company_workspace (id, company_id, workspace, created_at, updated_at) VALUES (:id, :company, :workspace, :now, :now)")
    await db_session.execute(insert, {"id": uuid.uuid4(), "company": account, "workspace": "partner", "now": now})
    row = (await db_session.execute(text("SELECT partner_types, platforms FROM company_workspace WHERE company_id = :id"), {"id": account})).one()
    assert (row.partner_types, row.platforms) == ([], [])
    for workspace in ("partner", "sales"):
        with pytest.raises(IntegrityError):
            async with db_session.begin_nested():
                await db_session.execute(insert, {"id": uuid.uuid4(), "company": account, "workspace": workspace, "now": now})


async def test_a_sales_deal_can_name_its_partner_and_only_a_known_role(db_session):
    account = await make_account(db_session, name="Acme", domain=f"a{uuid.uuid4().hex[:6]}.com")
    partner = await make_account(db_session, name="Westernacher", domain=f"w{uuid.uuid4().hex[:6]}.com")
    deal = await make_deal(db_session, account, source_partner_company_id=partner, partner_role="co_sell")
    assert (await db_session.execute(text("SELECT partner_role FROM deals WHERE id = :id"), {"id": deal})).scalar_one() == "co_sell"
    with pytest.raises(IntegrityError):
        async with db_session.begin_nested():
            await db_session.execute(text("UPDATE deals SET partner_role = 'reseller' WHERE id = :id"), {"id": deal})
