"""Partnerships step 3 (spec 46.6, 46.12): partner sourcing to backlog to prospecting inside Partnerships, its own Studio
jobs, and routing an account over from Sales."""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select, text

from gtm.modules.partner_accounts import sourcing as partner_accounts_sourcing
from gtm.modules.prospect_runs import queueing
from gtm.modules.sourcing import backlog, ingest, rework
from gtm.modules.sourcing.models import SourcingAccountRecord, StudioJobSlotRecord, StudioRunRecord
from gtm.platform import workspace
from gtm.platform.auth import Actor
from tests.gtm.factories import bearer, make_account, make_user, token_for
from tests.gtm.sourcing_helpers import NOW, FakeStudio, account, output, rows, run_through

PARTNER_SLOTS = ("partner.rework", "partner.prospecting", "partner.intent", "partner.outreach_drafter", "partner.reply_agent", "partner.deal_cycle", "partner.deal_cycle.single")


@pytest.fixture
def studio() -> FakeStudio:
    return FakeStudio()


async def _grant(session, user_id, *capabilities: str) -> None:
    for capability in capabilities:
        await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, :cap, true)"), {"id": user_id, "cap": capability})


async def _row(session, domain: str, *, section: str = "partner", status: str = "approved", **fields) -> SourcingAccountRecord:
    row = SourcingAccountRecord(
        id=uuid.uuid4(), section=section, motion="M3" if section == "partner" else "M1", domain=domain, company_name=fields.pop("name", domain.split(".")[0].title()),
        status=status, is_test=False, research_history=[], routing_notes=[], review_loop_state="none", created_at=NOW, updated_at=NOW, **fields,
    )  # fmt: skip
    session.add(row)
    await session.flush()
    return row


async def test_the_partner_jobs_are_there_and_all_off_until_an_admin_turns_them_on(db_session):
    slots = {slot.key: slot for slot in (await db_session.scalars(select(StudioJobSlotRecord).where(StudioJobSlotRecord.key.in_(PARTNER_SLOTS)))).all()}
    assert set(slots) == set(PARTNER_SLOTS) and not any(slot.enabled for slot in slots.values())
    assert slots["partner.prospecting"].studio_id == "6ae95d936c5ef4080035e14f" and slots["partner.rework"].kind == "agent"


async def test_m5_targets_land_in_partner_sourcing_and_keep_their_motion(db_session, studio):
    result = output([account("acme.com", "Acme")], cross_routed=[account("si-partner.com", "SI Partner", motion="M5", routed_from="M1")])
    await run_through(db_session, studio, "M1", result)
    placed = {row.domain: (row.section, row.motion) for row in await rows(db_session)}
    assert placed == {"acme.com": ("sales", "M1"), "si-partner.com": ("partner", "M5")}
    partner_run = StudioRunRecord(motion="M3")
    assert ingest._motion_of(partner_run, {"motion": "M5"}) == "M5" and ingest._motion_of(partner_run, {"motion": "M1"}) == "M3"


async def test_assigning_a_partner_row_gives_it_a_partner_owner_and_its_research_as_tags(db_session, monkeypatch):
    monkeypatch.setattr(queueing, "automatic_allowed", lambda: True)
    admin = await make_user(db_session, role="admin", name="Annie")
    actor = Actor(user_id=admin, email="annie@beacon.li", name="Annie", role="admin")
    sales_ae = await make_user(db_session, role="ae", name="Sandeep")
    shahruk = await make_user(db_session, role="ae", name="Shahruk")
    await _grant(db_session, shahruk, "partner_workspace")
    company = await make_account(db_session, name="Northwind", domain="northwind.com", assigned_to_id=sales_ae)
    research = {"partner_types": ["GSI"], "platforms": [{"platform": "SAP", "partner_tier": "Gold"}, {"platform": "Workday"}], "practice": {"name": "SAP practice", "consultants": 120}}
    row = await _row(db_session, "northwind.com", company_id=company, research=research, tier="A")
    await backlog.assign(db_session, actor, {"partner"}, [row.id], shahruk, NOW)
    owned = (await db_session.execute(text("SELECT ae_id, partner_types, platforms, practice, tier, motion FROM company_workspace WHERE company_id = :id AND workspace = 'partner'"), {"id": company})).one()
    assert (owned.ae_id, owned.partner_types, owned.platforms, owned.tier, owned.motion) == (shahruk, ["GSI"], ["SAP", "Workday"], "A", "M3") and owned.practice["consultants"] == 120
    await db_session.refresh(row)
    assert row.status == "assigned" and row.assign_synced_at is not None and row not in await backlog.pending_assignments(db_session)
    assert (await db_session.execute(text("SELECT assigned_to_id FROM companies WHERE id = :id"), {"id": company})).scalar_one() == sales_ae
    # partner.prospecting is off, so nothing went to find its people.
    assert not (await db_session.scalars(select(StudioRunRecord).where(StudioRunRecord.job_slot == "partner.prospecting"))).all()


async def test_a_sales_ae_takes_a_partner_row_into_the_sales_backlog_and_a_partner_ae_keeps_it(db_session, monkeypatch):
    monkeypatch.setattr(queueing, "automatic_allowed", lambda: False)
    admin = await make_user(db_session, role="admin", name="Annie")
    actor = Actor(user_id=admin, email="annie@beacon.li", name="Annie", role="admin")
    sales_ae = await make_user(db_session, role="ae", name="Sandeep")
    company = await make_account(db_session, name="Northwind", domain="northwind.com")
    row = await _row(db_session, "northwind.com", company_id=company)
    # A reviewer of partner sourcing only: the row can't be taken into Sales.
    held = await backlog.assign(db_session, actor, {"partner"}, [row.id], sales_ae, NOW)
    await db_session.refresh(row)
    assert held.changed == 0 and row.section == "partner" and row.assigned_ae_id is None
    moved = await backlog.assign(db_session, actor, {"partner", "sales"}, [row.id], sales_ae, NOW)
    await db_session.refresh(row)
    assert moved.changed == 1 and (row.section, row.assigned_ae_id) == ("sales", sales_ae)
    # Sales rules from here: it stays in Unassigned for an SDR, and the sales sync owns writing the AE.
    assert row.status in ("approved", "backlog") and row.assign_synced_at is None and row in await backlog.pending_assignments(db_session)
    assert (await db_session.execute(text("SELECT count(*) FROM company_workspace WHERE company_id = :id AND workspace = 'partner'"), {"id": company})).scalar_one() == 0


async def test_a_partner_row_whose_domain_is_already_in_the_sales_backlog_is_left_where_it_is(db_session, monkeypatch):
    monkeypatch.setattr(queueing, "automatic_allowed", lambda: False)
    admin = await make_user(db_session, role="admin", name="Annie")
    actor = Actor(user_id=admin, email="annie@beacon.li", name="Annie", role="admin")
    sales_ae = await make_user(db_session, role="ae", name="Sandeep")
    company = await make_account(db_session, name="Northwind", domain="northwind.com")
    await _row(db_session, "northwind.com", section="sales", company_id=company)
    row = await _row(db_session, "northwind.com", company_id=company)
    outcome = await backlog.assign(db_session, actor, {"partner", "sales"}, [row.id], sales_ae, NOW)
    await db_session.refresh(row)
    assert outcome.changed == 0 and outcome.skipped[0]["reason"] == "Already in the sales backlog" and row.section == "partner" and row.assigned_ae_id is None


async def test_a_partner_account_with_no_sdr_gets_the_default_one_and_a_chosen_sdr_wins(db_session, monkeypatch):
    from gtm.modules.sourcing import settings as sourcing_settings

    monkeypatch.setattr(queueing, "automatic_allowed", lambda: False)
    admin = await make_user(db_session, role="admin", name="Annie")
    actor = Actor(user_id=admin, email="annie@beacon.li", name="Annie", role="admin")
    shahruk = await make_user(db_session, role="ae", name="Shahruk")
    anand = await make_user(db_session, role="ae", name="Anandraj")
    sdr = await make_user(db_session, role="sdr", name="Dee")
    other = await make_user(db_session, role="sdr", name="Eve")
    for person in (shahruk, anand):
        await _grant(db_session, person, "partner_workspace")
    with pytest.raises(Exception, match="SDR"):
        await sourcing_settings.save_partner_sdr(db_session, admin, await make_user(db_session, role="marketing", name="Raghav"))
    await sourcing_settings.save_partner_sdr(db_session, admin, sdr)
    plain = await _row(db_session, "plain.com", company_id=await make_account(db_session, name="Plain", domain="plain.com"))
    chosen = await _row(db_session, "chosen.com", company_id=await make_account(db_session, name="Chosen", domain="chosen.com"))
    assert (await backlog.assign_sdr(db_session, {"partner"}, [chosen.id], other, NOW)).changed == 1
    await backlog.assign(db_session, actor, {"partner"}, [plain.id], shahruk, NOW)
    await backlog.assign(db_session, actor, {"partner"}, [chosen.id], anand, NOW)
    owners = {r.domain: r.sdr_id for r in (await db_session.execute(text("SELECT c.domain, w.sdr_id FROM company_workspace w JOIN companies c ON c.id = w.company_id WHERE w.workspace = 'partner'"))).all()}
    assert owners == {"plain.com": sdr, "chosen.com": other}
    # Partnerships lets one person be both AE and SDR (12 Nov): picked on the row, or the default itself.
    assert (await backlog.assign_sdr(db_session, {"partner"}, [chosen.id], anand, NOW)).changed == 1
    await sourcing_settings.save_partner_sdr(db_session, admin, shahruk)
    own_default = await make_account(db_session, name="Own", domain="own.com")
    await partner_accounts_sourcing.own(db_session, own_default, shahruk, None, None, None, admin, NOW)
    await db_session.flush()
    got = (await db_session.execute(text("SELECT ae_id, sdr_id FROM company_workspace WHERE company_id = :id AND workspace = 'partner'"), {"id": own_default})).one()
    assert got.ae_id == got.sdr_id == shahruk


async def test_a_partner_account_may_have_the_same_person_as_ae_and_sdr(db_session):
    from gtm.modules.accounts.models import CompanyWorkspaceRecord as W
    from gtm.modules.partner_accounts import writes
    from gtm.modules.partner_accounts.schemas import PartnerAccountChange

    ana, bo = await make_user(db_session, role="ae", name="Ana"), await make_user(db_session, role="ae", name="Bo")
    await _grant(db_session, ana, "partner_workspace")
    await _grant(db_session, bo, "partner_workspace")
    company = await make_account(db_session, name="Pair", domain="pair.com")
    await partner_accounts_sourcing.own(db_session, company, bo, None, None, None, ana, NOW)
    await writes.change(db_session, company, PartnerAccountChange(ae_id=ana, sdr_id=ana), NOW)
    row = await db_session.scalar(select(W).where(W.company_id == company, W.workspace == "partner"))
    assert (row.ae_id, row.sdr_id) == (ana, ana)
    # Moving only the AE leaves the same person as SDR.
    await writes.change(db_session, company, PartnerAccountChange(ae_id=bo), NOW)
    await db_session.refresh(row)
    assert (row.ae_id, row.sdr_id) == (bo, ana)


async def test_a_partner_account_finds_its_people_with_partner_prospecting_once_it_is_on(db_session, monkeypatch):
    monkeypatch.setattr(queueing, "automatic_allowed", lambda: True)
    slot = await db_session.get(StudioJobSlotRecord, "partner.prospecting")
    slot.enabled, slot.webhook_sealed = True, "https://studio.example/webhook/partner-prospecting"
    company = await make_account(db_session, name="Contoso", domain="contoso.com")
    row = await _row(db_session, "contoso.com", company_id=company, status="assigned")
    run = await queueing.on_assignment(db_session, row, NOW)
    assert run is not None and run.job_slot == "partner.prospecting" and run.section == "partner"


async def test_a_partner_row_is_reworked_by_the_partner_agent_once_it_is_on(db_session):
    shared = await db_session.get(StudioJobSlotRecord, rework.SLOT)
    shared.enabled, shared.kind, shared.studio_id = True, "agent", "agent-shared"
    sales_row = await _row(db_session, "sales-co.com", section="sales", status="rework_requested")
    partner_row = await _row(db_session, "partner-co.com", status="rework_requested")
    assert await rework.plan(db_session, NOW) == 1
    used = {run.request["sourcing_account_id"]: run.job_slot for run in (await db_session.scalars(select(StudioRunRecord))).all()}
    assert used == {str(sales_row.id): rework.SLOT}  # The partner agent is off: the partner row waits, and never goes to the shared one.
    from gtm.modules.sourcing import runs as sourcing_runs

    assert "1 account is waiting for the Partnerships re-work workflow" in (await sourcing_runs.partner_waiting(db_session) or "")
    await db_session.execute(text("DELETE FROM studio_run_log"))
    await db_session.execute(text("DELETE FROM studio_run_log"))
    partner = await db_session.get(StudioJobSlotRecord, rework.PARTNER_SLOT)
    partner.enabled = True
    assert await rework.plan(db_session, NOW) == 2
    used = {run.request["sourcing_account_id"]: run.job_slot for run in (await db_session.scalars(select(StudioRunRecord))).all()}
    assert used[str(partner_row.id)] == rework.PARTNER_SLOT and used[str(sales_row.id)] == rework.SLOT


async def test_m3_research_waits_for_its_own_slot_and_never_uses_the_shared_one(db_session):
    from gtm.modules.sourcing import runs as sourcing_runs
    from gtm.modules.sourcing import settings as sourcing_settings
    from gtm.platform.errors import Conflict

    shared = await db_session.get(StudioJobSlotRecord, "sourcing.research")
    shared.enabled, shared.kind, shared.studio_id = True, "agent", "agent-shared"
    assert (await sourcing_settings.slot_for_motion(db_session, "M3")).key == "partner.research"
    assert not (await sourcing_settings.slot_for_motion(db_session, "M3")).ready
    assert (await sourcing_runs.partner_waiting(db_session) or "").startswith("Waiting for the Partnerships research workflow to be set up.")
    with pytest.raises(Conflict):
        await sourcing_runs.queue_run(db_session, "M3")
    assert (await sourcing_settings.slot_for_motion(db_session, "M1")).key == "sourcing.research"


async def test_a_partner_account_is_never_queued_for_sales_prospecting(db_session):
    admin = await make_user(db_session, role="admin", name="Annie")
    company = await make_account(db_session, name="Northwind", domain="northwind.com")
    sales_slot = await db_session.get(StudioJobSlotRecord, queueing.SLOT)
    sales_slot.enabled, sales_slot.kind, sales_slot.studio_id = True, "agent", "agent-sales"
    assert await queueing.queue_run(db_session, sales_slot, company, "new", NOW, section="partner", started_by=admin) is None
    assert await queueing.queue_run(db_session, sales_slot, company, "new", NOW, section="sales", started_by=admin) is not None


async def test_partner_sourcing_takes_working_in_partnerships_too(api, db_session):
    reviewer = await make_user(db_session, role="ae")
    await _grant(db_session, reviewer, "review_partner_sourcing")
    headers = bearer(token_for(reviewer, "ae"))
    assert (await api.get("/api/v2/sourcing/queue", params={"section": "partner"}, headers=headers)).status_code == 403
    await _grant(db_session, reviewer, "partner_workspace")
    assert (await api.get("/api/v2/sourcing/queue", params={"section": "partner"}, headers={**headers, workspace.HEADER: "partner"})).status_code == 200


async def test_annie_routes_an_account_research_row_to_partner_sourcing_and_nothing_in_sales_is_undone(api, db_session):
    annie = await make_user(db_session, role="admin", name="Annie")
    sales_ae = await make_user(db_session, role="ae", name="Sandeep")
    company = await make_account(db_session, name="Fabrikam", domain="fabrikam.com", assigned_to_id=sales_ae)
    row = await _row(db_session, "fabrikam.com", section="sales", status="pending_review", company_id=company, research={"partner_types": ["BSI"]}, tier="B")
    routed = await api.post("/api/v2/sourcing/queue/route-to-partnerships", json={"ids": [str(row.id)]}, headers=bearer(token_for(annie, "admin")))
    assert routed.status_code == 200 and routed.json()["changed"] == 1
    partner = (await rows(db_session, section="partner", domain="fabrikam.com"))[0]
    assert (partner.status, partner.research, partner.tier, partner.company_id) == ("pending_review", {"partner_types": ["BSI"]}, "B", company)
    await db_session.refresh(row)
    assert (row.status, row.ignore_reason) == ("ignored", "routed_to_partnerships")
    assert (await db_session.execute(text("SELECT assigned_to_id FROM companies WHERE id = :id"), {"id": company})).scalar_one() == sales_ae
    rep = await make_user(db_session, role="ae")
    await _grant(db_session, rep, "review_sales_sourcing")
    other = await _row(db_session, "other.com", section="sales", status="pending_review")
    assert (await api.post("/api/v2/sourcing/queue/route-to-partnerships", json={"ids": [str(other.id)]}, headers=bearer(token_for(rep, "ae")))).status_code == 403


async def test_avinash_routes_a_marketing_company_straight_to_the_partner_backlog(api, db_session):
    avinash = await make_user(db_session, role="admin", name="Avinash")
    company = await make_account(db_session, name="Litware", domain="litware.com", lead_origin="marketing")
    headers = bearer(token_for(avinash, "admin"))
    first = (await api.post("/api/v2/partner-accounts/route-from-marketing", json={"company_id": str(company)}, headers=headers)).json()
    assert first["routed"] is True
    placed = (await rows(db_session, section="partner", domain="litware.com"))[0]
    assert (placed.status, placed.company_id, placed.assigned_ae_id) == ("approved", company, None)
    again = (await api.post("/api/v2/partner-accounts/route-from-marketing", json={"company_id": str(company)}, headers=headers)).json()
    assert again["routed"] is False and len(await rows(db_session, section="partner", domain="litware.com")) == 1


async def test_partner_sourcing_ships_with_whats_new_and_two_simulations(db_session):
    release = (await db_session.execute(text("SELECT notes_by_persona, simulation_personas FROM release WHERE version = 'v4.25-p-sourcing'"))).one()
    assert set(release.notes_by_persona) == {"partner", "admin", "annie"}
    assert release.simulation_personas == {"partner-sourcing-review": ["partner"], "route-to-partnerships": ["annie", "admin"]}
