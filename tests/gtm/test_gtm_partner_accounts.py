"""Partner accounts (spec 46.4, 46.4a): Partnerships' tags, who edits them, and a company's own row in Partnerships."""
from __future__ import annotations

import json
import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from gtm.modules.accounts import partner_only, partner_vocabulary
from gtm.platform import workspace
from gtm.platform.picklists import defaults, registered
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, make_account, make_deal, make_prospect, make_user, token_for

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


async def _partner_row(session, company, *, ae=None, sdr=None, **tags) -> None:
    now = utc_now_naive()
    await session.execute(
        text(
            "INSERT INTO company_workspace (id, company_id, workspace, ae_id, sdr_id, partner_types, platforms, tier, created_at, updated_at) "
            "VALUES (:id, :company, 'partner', :ae, :sdr, CAST(:types AS jsonb), CAST(:platforms AS jsonb), :tier, :now, :now)"
        ),
        {"id": uuid.uuid4(), "company": company, "ae": ae, "sdr": sdr, "types": json.dumps(tags.get("types", [])), "platforms": json.dumps(tags.get("platforms", [])), "tier": tags.get("tier"), "now": now},
    )


async def test_sales_never_lists_or_counts_a_partner_only_company_but_keeps_one_it_works(api, db_session):
    rep, rep_headers = await _person(db_session, "admin")
    only = await make_account(db_session, name="Partner Only Co", domain=f"p{uuid.uuid4().hex[:6]}.com")
    shared = await make_account(db_session, name="Shared Co", domain=f"s{uuid.uuid4().hex[:6]}.com", assigned_to_id=rep)
    with_deal = await make_account(db_session, name="Deal Co", domain=f"d{uuid.uuid4().hex[:6]}.com")
    await make_deal(db_session, with_deal, stage="demo_done")
    for company in (only, shared, with_deal):
        await _partner_row(db_session, company)
    await make_prospect(db_session, only, first_name="Hidden")
    await make_prospect(db_session, shared, first_name="Shown")
    listed = {item["name"] for item in (await api.get("/api/v2/accounts", params={"limit": 200, "origin": "all"}, headers=rep_headers)).json()["items"]}
    assert "Partner Only Co" not in listed and {"Shared Co", "Deal Co"} <= listed
    people = {item["name"].split(" ")[0] for item in (await api.get("/api/v2/prospects", params={"limit": 200}, headers=rep_headers)).json()["items"]}
    assert "Hidden" not in people and "Shown" in people
    hidden = set((await db_session.execute(partner_only.partner_only_ids())).scalars())
    assert only in hidden and not {shared, with_deal} & hidden
    # Inside Partnerships the rule doesn't apply: a partner page sees every partner account.
    partner_view = (await api.get("/api/v2/partner-accounts", headers={**rep_headers, workspace.HEADER: "partner"})).json()
    assert {"Partner Only Co", "Shared Co", "Deal Co"} <= {item["name"] for item in partner_view["items"]}


async def test_the_partner_list_filters_by_every_tag_and_the_record_says_when_sales_works_it(api, db_session):
    _, headers = await _person(db_session, "ae", partner=True)
    sales_ae = await make_user(db_session, role="ae", name="Sandeep")
    gsi = await make_account(db_session, name="Westernacher", domain=f"w{uuid.uuid4().hex[:6]}.com", assigned_to_id=sales_ae)
    isv = await make_account(db_session, name="Hitachi", domain=f"h{uuid.uuid4().hex[:6]}.com")
    await make_deal(db_session, gsi, stage="demo_done")
    await _partner_row(db_session, gsi, types=["GSI"], platforms=["SAP", "Workday"], tier="A")
    await _partner_row(db_session, isv, types=["ISV"], platforms=["Salesforce"], tier="B")
    names = lambda response: [item["name"] for item in response.json()["items"]]  # noqa: E731
    partner = {**headers, workspace.HEADER: "partner"}
    assert names(await api.get("/api/v2/partner-accounts", params={"partner_type": "GSI"}, headers=partner)) == ["Westernacher"]
    assert names(await api.get("/api/v2/partner-accounts", params={"platform": ["Workday", "Salesforce"]}, headers=partner)) == ["Hitachi", "Westernacher"]
    assert names(await api.get("/api/v2/partner-accounts", params={"tier": "B"}, headers=partner)) == ["Hitachi"]
    record = (await api.get(f"/api/v2/partner-accounts/{gsi}", headers=partner)).json()
    assert record["also_sales"] == {"ae": "Sandeep", "deal_stage": record["also_sales"]["deal_stage"]} and record["also_sales"]["deal_stage"]
    assert (await api.get(f"/api/v2/partner-accounts/{isv}", headers=partner)).json()["also_sales"] is None
    _, outsider = await _person(db_session, "ae")
    assert (await api.get("/api/v2/partner-accounts", headers=outsider)).status_code == 403


async def test_partner_owners_come_from_the_team_and_its_live_partner_deals_follow(api, db_session):
    shahruk, headers = await _person(db_session, "ae", partner=True)
    anand, _ = await _person(db_session, "sdr", partner=True)
    sales_rep, _ = await _person(db_session, "ae")
    company = await make_account(db_session, name="Devsinc", domain=f"d{uuid.uuid4().hex[:6]}.com", assigned_to_id=sales_rep)
    await _partner_row(db_session, company)
    live = await make_deal(db_session, company, stage="p_identified", workspace="partner")
    lost = await make_deal(db_session, company, stage="p_lost", workspace="partner")
    partner = {**headers, workspace.HEADER: "partner"}
    url = f"/api/v2/partner-accounts/{company}"
    assert (await api.patch(url, json={"ae_id": str(sales_rep)}, headers=partner)).status_code == 422
    assert (await api.patch(url, json={"ae_id": str(shahruk), "sdr_id": str(shahruk)}, headers=partner)).status_code == 200  # one person may be both (12 Nov)
    assert (await api.patch(url, json={"tier": "Z"}, headers=partner)).status_code == 422
    saved = await api.patch(url, json={"ae_id": str(shahruk), "sdr_id": str(anand), "tier": "A", "partner_types": ["GSI", "ISV"]}, headers=partner)
    assert saved.status_code == 200 and saved.json()["ae"]["id"] == str(shahruk) and saved.json()["partner_types"] == ["GSI", "ISV"]
    owners = lambda deal: db_session.execute(text("SELECT assigned_to_id, sdr_id FROM deals WHERE id = :id"), {"id": deal})  # noqa: E731
    assert tuple((await owners(live)).one()) == (shahruk, anand) and tuple((await owners(lost)).one()) != (shahruk, anand)
    sales = (await db_session.execute(text("SELECT assigned_to_id FROM companies WHERE id = :id"), {"id": company})).scalar_one()
    assert sales == sales_rep  # The sales account's AE never changes from here.


async def test_a_partner_names_itself_on_a_sales_deal_and_sales_sees_only_its_name(api, db_session):
    _, headers = await _person(db_session, "ae", partner=True)
    admin, admin_headers = await _person(db_session, "admin")
    partner_co = await make_account(db_session, name="Westernacher", domain=f"w{uuid.uuid4().hex[:6]}.com")
    customer = await make_account(db_session, name="Acme", domain=f"a{uuid.uuid4().hex[:6]}.com", assigned_to_id=admin)
    await _partner_row(db_session, partner_co)
    sales_deal = await make_deal(db_session, customer, stage="demo_done")
    partner = {**headers, workspace.HEADER: "partner"}
    linked = await api.post(f"/api/v2/partner-accounts/{partner_co}/sales-deals", json={"deal_id": str(sales_deal), "role": "co_sell"}, headers=partner)
    assert linked.status_code == 200 and [(d["name"], d["role"]) for d in linked.json()["sourced_sales_deals"]] == [("Acme - Beacon", "co_sell")]
    assert (await api.get(f"/api/v2/deals/{sales_deal}", headers=admin_headers)).json()["partner"] == "Westernacher"
    own = await make_deal(db_session, partner_co, stage="p_identified", workspace="partner")
    assert (await api.post(f"/api/v2/partner-accounts/{partner_co}/sales-deals", json={"deal_id": str(own), "role": "sourced"}, headers=partner)).status_code == 422
    unlinked = await api.delete(f"/api/v2/partner-accounts/{partner_co}/sales-deals/{sales_deal}", headers=partner)
    assert unlinked.json()["sourced_sales_deals"] == [] and (await api.get(f"/api/v2/deals/{sales_deal}", headers=admin_headers)).json()["partner"] is None


async def test_a_partner_user_finds_sales_deals_to_name_the_partner_on(api, db_session):
    _, headers = await _person(db_session, "ae", partner=True)
    customer = await make_account(db_session, name="Globex", domain=f"g{uuid.uuid4().hex[:6]}.com")
    await make_deal(db_session, customer, name="Globex - Beacon", stage="demo_done")
    await make_deal(db_session, customer, name="Globex - Partnership", stage="p_identified", workspace="partner")
    found = (await api.get("/api/v2/partner-accounts/sales-deal-options", params={"q": "globex"}, headers={**headers, workspace.HEADER: "partner"})).json()
    assert [option["name"] for option in found] == ["Globex - Beacon"] and found[0]["account"] == "Globex"


async def test_partner_accounts_ship_with_whats_new_and_their_simulation(db_session):
    release = (await db_session.execute(text("SELECT notes_by_persona, simulation_ids, simulation_personas FROM release WHERE version = 'v4.24-p-accounts'"))).one()
    assert set(release.notes_by_persona) == {"partner", "admin"} and release.simulation_ids == ["partner-accounts"]
    assert release.simulation_personas == {"partner-accounts": ["partner"]}


async def test_empty_filters_ask_for_nothing_and_a_bad_owner_id_says_so(api, db_session):
    _, headers = await _person(db_session, "ae", partner=True)
    partner = {**headers, workspace.HEADER: "partner"}
    empty = await api.get("/api/v2/partner-accounts?partner_type=&platform=&tier=&motion=&source=&ae=&sdr=&sort=name", headers=partner)
    assert empty.status_code == 200
    assert (await api.get("/api/v2/partner-accounts", params={"ae": "not-an-id"}, headers=partner)).status_code == 422
