"""Partnerships is a workspace of its own (spec 46.1, 46.2, 46.15).

Admins and the people given ``partner_workspace`` may work there, and the API refuses everyone else. A request
in one workspace sees only that workspace's deals, through the ORM and through Core tables alike, so no sales page can
show a partner deal and the partner pages are the same pages reading partner rows.
"""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import column, exists, func, select, text, update

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.deals import stages
from gtm.modules.deals.models import DealRecord
from gtm.platform import workspace
from gtm.platform.identity import capabilities_for
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, make_account, make_deal, make_user, token_for

PARTNER = {workspace.HEADER: "partner"}


async def _grant(session, user_id) -> None:
    await session.execute(
        text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'partner_workspace', true)"), {"id": user_id}
    )


async def _person(session, role="ae", *, partner=False) -> tuple[uuid.UUID, dict[str, str]]:
    user_id = await make_user(session, role=role)
    if partner:
        await _grant(session, user_id)
    return user_id, bearer(token_for(user_id, role))


async def _two_deals(session) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    account = await make_account(session, name="Westernacher", domain=f"w{uuid.uuid4().hex[:6]}.com")
    sales = await make_deal(session, account, name="Westernacher - Beacon", stage="demo_done")
    partner = await make_deal(session, account, name="Westernacher - Partnership", stage="p_pilot_scoping", workspace="partner")
    return account, sales, partner


def test_every_model_of_a_scoped_table_maps_its_workspace():
    import app.models  # noqa: F401  the legacy models too
    import gtm.app  # noqa: F401

    names = {cls.__module__ + "." + cls.__name__ for cls in workspace.scoped_classes()}
    assert names >= {"gtm.modules.deals.models.DealRecord", "app.models.deal.Deal"}


async def test_admins_have_it_and_anyone_else_only_when_given(db_session):
    for role in ("admin", "superadmin", "ceo", "sales_head"):
        assert workspace.CAPABILITY in await capabilities_for(db_session, role, await make_user(db_session, role=role)), role
    rep = await make_user(db_session, role="ae")
    assert workspace.CAPABILITY not in await capabilities_for(db_session, "ae", rep)
    await _grant(db_session, rep)
    assert workspace.CAPABILITY in await capabilities_for(db_session, "ae", rep)


async def test_people_without_it_get_403_and_a_wrong_workspace_400(api, db_session):
    for role in ("ae", "sdr", "marketing", "marketing_head"):
        _, headers = await _person(db_session, role)
        answer = await api.get("/api/v2/deals", headers={**headers, **PARTNER})
        assert answer.status_code == 403, role
    _, headers = await _person(db_session, "ae", partner=True)
    assert (await api.get("/api/v2/deals", headers={**headers, workspace.HEADER: "finance"})).status_code == 400
    assert (await api.get("/api/v2/deals", headers=PARTNER)).status_code == 403


async def test_each_workspace_sees_only_its_own_deals(api, db_session):
    _, sales_id, partner_id = await _two_deals(db_session)
    _, headers = await _person(db_session, "admin", partner=True)

    in_sales = (await api.get("/api/v2/deals", headers=headers)).text
    in_partner = (await api.get("/api/v2/deals", headers={**headers, **PARTNER})).text
    assert str(sales_id) in in_sales and str(partner_id) not in in_sales
    assert str(partner_id) in in_partner and str(sales_id) not in in_partner
    assert (await api.get(f"/api/v2/deals/{partner_id}", headers=headers)).status_code == 404
    assert (await api.get(f"/api/v2/deals/{partner_id}", headers={**headers, **PARTNER})).status_code == 200


SALES_PAGES = [
    "/api/v2/deal-cycle/day-review", "/api/v2/my-day", "/api/v2/accounts?has_open_deal=true", "/api/v2/deals/options", "/api/v2/plan/team",
    "/api/v2/plan/attainment", "/api/v2/analytics/funnel", *(f"/api/v2/analytics/{view}" for view in ("deals", "movement", "outcomes", "forecast", "risks",
    "cohorts", "accounts", "activity", "mine")),
]  # fmt: skip


@pytest.mark.parametrize("path", SALES_PAGES)
async def test_sales_pages_never_show_a_partner_deal(api, db_session, path):
    _, _, partner_id = await _two_deals(db_session)
    owner, headers = await _person(db_session, "ceo")
    await db_session.execute(text("UPDATE deals SET assigned_to_id = :owner WHERE id = :id"), {"owner": owner, "id": partner_id})
    await db_session.execute(
        text("INSERT INTO deal_stage_history (id, deal_id, from_stage, to_stage, changed_at) VALUES (:id, :deal, 'p_identified', 'p_pilot_scoping', now())"),
        {"id": uuid.uuid4(), "deal": partner_id},
    )
    answer = await api.get(path, headers=headers)
    assert answer.status_code == 200, answer.text[:300]
    for partner_only in (str(partner_id), "Westernacher - Partnership", "p_pilot_scoping", "p_identified", "PILOT SCOPING", "p_lost", "p_not_a_fit"):
        assert partner_only not in answer.text, partner_only


async def test_the_legacy_app_reads_only_this_workspace_too(db_session):
    """Search, the board's stage moves and every other /api/v1 route read deals through the legacy model."""
    from app.models.deal import Deal
    from app.services.deal_stages import get_configured_default_deal_stage, resolve_valid_deal_stage

    account, sales_id, partner_id = await _two_deals(db_session)
    names = select(Deal.name).where(Deal.company_id == account)
    assert set((await db_session.execute(names)).scalars()) == {"Westernacher - Beacon"}
    assert await resolve_valid_deal_stage(db_session, "p_pilot_live") is None
    workspace.scope(db_session, "partner")
    try:
        assert set((await db_session.execute(names)).scalars()) == {"Westernacher - Partnership"}
        assert await db_session.get(Deal, sales_id) is None
        assert await resolve_valid_deal_stage(db_session, "p_pilot_live") == "p_pilot_live"
        assert await resolve_valid_deal_stage(db_session, "demo_done") is None
        assert await get_configured_default_deal_stage(db_session) == "p_identified"
    finally:
        workspace.scope(db_session, "sales")


async def test_core_tables_read_only_this_workspace(db_session):
    account, sales_id, partner_id = await _two_deals(db_session)
    deals = workspace.table("deals", column("id"), column("company_id"), column("stage"))
    aliased = deals.alias("other_deals")

    async def ids(statement) -> set:
        return set((await db_session.execute(statement)).scalars())

    assert await ids(select(deals.c.id).where(deals.c.company_id == account)) == {sales_id}
    assert await ids(select(aliased.c.id).where(aliased.c.company_id == account)) == {sales_id}
    has_deal = exists(select(1).select_from(deals).where(deals.c.company_id == AccountRecord.id, deals.c.stage == "p_pilot_scoping"))
    # Counted from a subquery, as the lists count their rows: the table keeps its own name inside.
    wrapped = select(AccountRecord.id).where(AccountRecord.id.in_(select(deals.c.company_id))).subquery()
    assert await db_session.scalar(select(func.count()).select_from(wrapped).where(wrapped.c.id == account)) == 1
    assert await ids(select(AccountRecord.id).where(AccountRecord.id == account, has_deal)) == set()
    await db_session.execute(update(deals).where(deals.c.company_id == account).values(stage="demo_scheduled"))
    workspace.scope(db_session, "partner")
    try:
        assert await ids(select(deals.c.id).where(deals.c.company_id == account)) == {partner_id}
        assert await ids(select(AccountRecord.id).where(AccountRecord.id == account, has_deal)) == {account}
        assert await db_session.scalar(select(DealRecord.stage).where(DealRecord.id == partner_id)) == "p_pilot_scoping"
        everyone = select(DealRecord.id).where(DealRecord.company_id == account).execution_options(**workspace.ALL_WORKSPACES)
        assert await ids(everyone) == {sales_id, partner_id}
    finally:
        workspace.scope(db_session, "sales")


async def test_a_new_deal_joins_the_workspace_it_is_made_in(db_session):
    account = await make_account(db_session, name="Mastek", domain=f"m{uuid.uuid4().hex[:6]}.com")
    workspace.scope(db_session, "partner")
    try:
        now = utc_now_naive()
        deal = DealRecord(company_id=account, name="Mastek - Partnership", stage="p_identified", pipeline_type="deal", email_cc_alias=uuid.uuid4().hex[:12],
                          created_at=now, updated_at=now)  # fmt: skip
        db_session.add(deal)
        await db_session.flush()
        assert deal.workspace == "partner"
        assert (await stages.load(db_session)).stages[0].id == "p_identified"
    finally:
        workspace.scope(db_session, "sales")
    assert (await stages.load(db_session)).stages[0].id == "reprospect"


async def test_me_says_where_someone_works_and_opens(api, db_session):
    _, ae = await _person(db_session, "ae")
    _, admin = await _person(db_session, "admin")
    _, partner_admin = await _person(db_session, "admin", partner=True)
    _, ceo = await _person(db_session, "ceo", partner=True)
    me = (await api.get("/api/v2/me", headers=ae)).json()
    assert me["workspaces"] == ["sales"] and me["home_workspace"] == "sales"
    # An admin has it by role and opens in Sales; one given it personally is on the partnerships team.
    me = (await api.get("/api/v2/me", headers=admin)).json()
    assert me["workspaces"] == ["sales", "partner", "marketing"] and me["home_workspace"] == "sales"
    assert (await api.get("/api/v2/me", headers=partner_admin)).json()["home_workspace"] == "partner"
    me = (await api.get("/api/v2/me", headers=ceo)).json()
    assert me["workspaces"] == ["sales", "partner", "marketing"] and me["home_workspace"] == "sales"
    await api.put("/api/v2/me/preferences/workspace.last", headers=ceo, json={"value": "partner"})
    assert (await api.get("/api/v2/me", headers=ceo)).json()["home_workspace"] == "partner"


async def test_partner_pipeline_shows_its_own_stages(api, db_session):
    await _two_deals(db_session)
    _, headers = await _person(db_session, "ae", partner=True)
    partner = (await api.get("/api/v2/deals", headers={**headers, **PARTNER})).json()
    sales = (await api.get("/api/v2/deals", headers=headers)).json()
    assert "p_pilot_scoping" in str(partner) and "closed_won" not in str(partner)
    assert "p_pilot_scoping" not in str(sales)


async def test_settings_pipeline_edits_the_workspace_it_is_in(api, db_session):
    _, headers = await _person(db_session, "admin", partner=True)
    partner = {**headers, **PARTNER}
    sales_before = (await api.get("/api/v2/settings/pipeline", headers=headers)).json()["stages"]
    stages_now = (await api.get("/api/v2/settings/pipeline", headers=partner)).json()["stages"]
    assert [stage["id"] for stage in stages_now][:2] == ["p_identified", "p_first_meeting_scheduled"]
    new = {"id": None, "label": "Joint business plan", "group": "active", "color": "teal", "funnel": "mofu", "stall_days": 12, "probability": 0.5, "rules": {}}

    saved = (await api.put("/api/v2/settings/pipeline", json={"stages": [*stages_now[:7], new, *stages_now[7:]]}, headers=partner)).json()

    added = next(stage for stage in saved["stages"] if stage["label"] == "Joint business plan")
    assert (added["id"], added["stall_days"], added["probability"]) == ("p_joint_business_plan", 12, 0.5)
    assert (await api.get("/api/v2/settings/pipeline", headers=headers)).json()["stages"] == sales_before
    row = (await db_session.execute(text("SELECT deal_stage_settings, partner_stage_settings, partner_funnel_config FROM workspace_settings WHERE id = 1"))).one()
    assert "p_joint_business_plan" in [stage["id"] for stage in row.partner_stage_settings]
    assert "p_joint_business_plan" not in str(row.deal_stage_settings)
    assert row.partner_funnel_config["stuck_thresholds_days"]["p_joint_business_plan"] == 12


async def test_a_partner_page_never_starts_a_sales_agent(db_session):
    from gtm.modules.sourcing.models import StudioRunRecord
    from gtm.platform.errors import Forbidden

    def run(slot: str) -> StudioRunRecord:
        return StudioRunRecord(id=uuid.uuid4(), job_slot=slot, status="queued", is_test=False, counts={}, skipped=[])

    workspace.scope(db_session, "partner")
    try:
        db_session.add(run("deal_cycle"))
        with pytest.raises(Forbidden):
            await db_session.flush()
        await db_session.rollback()
        workspace.scope(db_session, "partner")
        db_session.add_all([run("partner.deal_cycle"), run("prospecting.fix")])
        await db_session.flush()
    finally:
        workspace.scope(db_session, "sales")
    db_session.add(run("deal_cycle"))
    await db_session.flush()


async def test_each_pipeline_gets_its_own_stage_rules(api, db_session):
    _, headers = await _person(db_session, "ae", partner=True)
    partner = (await api.get("/api/v2/deals/options", headers={**headers, **PARTNER})).json()["stage_rules"]
    sales = (await api.get("/api/v2/deals/options", headers=headers)).json()["stage_rules"]
    assert {rule["value"] for rule in partner} == {"p_signed", "p_not_a_fit", "p_on_hold", "p_lost", "p_dormant"}
    assert all(rule["flags"].get("needs_note") for rule in partner)
    assert next(rule for rule in partner if rule["value"] == "p_lost")["flags"]["counts_as_lost"] is True
    assert sales and not any(rule["value"].startswith("p_") for rule in sales)


async def test_partner_closed_lanes_need_a_stage_note_and_sales_is_unchanged(db_session):
    from gtm.modules.deals import stage_notes

    sales = await stage_notes.stages_needing_note(db_session)
    assert not any(stage.startswith("p_") for stage in sales) and "closed_lost" in sales
    workspace.scope(db_session, "partner")
    try:
        assert await stage_notes.stages_needing_note(db_session) == {"p_signed", "p_not_a_fit", "p_on_hold", "p_lost", "p_dormant"}
    finally:
        workspace.scope(db_session, "sales")


async def test_a_partner_deal_owner_never_becomes_the_sales_account_owner(db_session):
    """Spec 45.5 writes a live deal's new AE onto its account. The account's AE is its sales owner, so a partner deal doesn't."""
    from app.models.deal import Deal
    from app.services.sdr_reassignment import deal_owner_to_account

    account, sales_id, partner_id = await _two_deals(db_session)
    partner_ae, sales_ae = await make_user(db_session, role="admin"), await make_user(db_session, role="ae")
    await db_session.execute(text("UPDATE deals SET assigned_to_id = :who WHERE id = :id"), {"who": partner_ae, "id": partner_id})
    await db_session.execute(text("UPDATE deals SET assigned_to_id = :who WHERE id = :id"), {"who": sales_ae, "id": sales_id})
    owner = text("SELECT assigned_to_id FROM companies WHERE id = :id")
    workspace.scope(db_session, "partner")
    try:
        await deal_owner_to_account(db_session, await db_session.get(Deal, partner_id), is_sdr=False)
        await db_session.flush()
    finally:
        workspace.scope(db_session, "sales")
    assert await db_session.scalar(owner, {"id": account}) is None
    await deal_owner_to_account(db_session, await db_session.get(Deal, sales_id), is_sdr=False)
    await db_session.flush()
    assert await db_session.scalar(owner, {"id": account}) == sales_ae


async def test_assigning_a_partner_queue_row_never_writes_the_sales_owner_or_starts_sales_outreach(db_session):
    """The sales tick wrote ``companies.assigned_to_id`` and started a sales campaign for any assigned row. A partner row's
    assignee is Partnerships' own owner (step 3): written on its partner row, never on the company or its sales outreach."""
    from app.tasks.sourcing import sync_assignments
    from gtm.modules.sourcing import backlog
    from tests.gtm.test_gtm_sourcing_backlog import actor_for, add, backlog_row

    ae = await make_user(db_session, role="ae", name="Ada AE", email="ada@beacon.test")
    await _grant(db_session, ae)  # A partner row goes to someone on the partnerships team.
    partner_sdr = await make_user(db_session, role="sdr", name="Pat")
    await _grant(db_session, partner_sdr)  # ... with an SDR from there too.
    admin = actor_for(await make_user(db_session, role="admin", name="Annie"))
    existing = await make_account(db_session, name="Westernacher", domain="westernacher.com")
    row, sales_row = await add(
        db_session, backlog_row("westernacher.com", company_name="Westernacher", section="partner", motion="M3", assigned_sdr_id=partner_sdr), backlog_row("salesco.com", company_name="Sales Co"),
    )  # fmt: skip

    await backlog.assign(db_session, admin, {"partner"}, [row.id], ae, utc_now_naive())
    sales_ae = await make_user(db_session, role="ae", name="Sam AE", email="sam@beacon.test")
    await backlog.assign(db_session, admin, {"sales"}, [sales_row.id], sales_ae, utc_now_naive())
    assert row.status == "assigned" and row.assigned_ae_id == ae
    row_id, row_class = row.id, type(row)

    assert await sync_assignments(db_session) == 1  # Only the sales row.
    db_session.expire_all()
    company = await db_session.get(AccountRecord, existing)
    assert company.assigned_to_id is None and company.assigned_rep is None
    # Synced on the partner side, so the sales tick never picks it up.
    assert (await db_session.get(row_class, row_id)).assign_synced_at is not None
    partner_owner = (await db_session.execute(text("SELECT ae_id FROM company_workspace WHERE company_id = :c AND workspace = 'partner'"), {"c": existing})).scalar_one()
    assert partner_owner == ae
    titles = (await db_session.execute(text("SELECT title FROM notifications WHERE user_id = :u"), {"u": sales_ae})).scalars().all()
    assert titles == ["New account: Sales Co"]
