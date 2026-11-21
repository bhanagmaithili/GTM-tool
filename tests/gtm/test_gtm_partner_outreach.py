"""Partnerships step 4a (spec 46.4, 46.7, 46.8, 46.10): partner prospects, campaigns and Review & send, kept apart from
Sales, with outreach suppression across both, and partner drafts and replies only from Partnerships' own agents."""
from __future__ import annotations

import json
import uuid
from datetime import timedelta

from sqlalchemy import select, text

from gtm.modules.outreach import campaign, drafter, page, replies
from gtm.modules.outreach.system_tasks import tasks
from gtm.modules.outreach.vocabulary import START_ACTION
from gtm.modules.sales_library import parsing
from gtm.modules.sales_library.models import LibraryItemRecord
from gtm.modules.sequences import enroll, rules, service
from gtm.modules.sequences.models import EnrollmentRecord, SequenceRecord
from gtm.modules.sequences.schemas import EnrollIn
from gtm.modules.sourcing import backlog, runs
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import NotFound
from tests.gtm.factories import bearer, make_account, make_deal, make_user, token_for
from tests.gtm.sourcing_helpers import NOW, FakeStudio, wire_agents
from tests.gtm.test_gtm_partner_sourcing_flow import _row
from tests.gtm.test_gtm_outreach import admin_actor, draft_of, email_step, enrolled, person, rep_actor, sequence_with, set_slot, soon


async def _grant(session, user_id) -> None:
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'partner_workspace', true)"), {"id": user_id})


async def _partner_company(session, name: str, *, ae: uuid.UUID | None = None, sdr: uuid.UUID | None = None, sales_ae: uuid.UUID | None = None) -> uuid.UUID:
    company = await make_account(session, name=name, domain=f"{name.lower()}{uuid.uuid4().hex[:12]}.com", assigned_to_id=sales_ae)
    await session.execute(
        text("INSERT INTO company_workspace (id, company_id, workspace, ae_id, sdr_id, created_at, updated_at) VALUES (:id, :company, 'partner', :ae, :sdr, now(), now())"),
        {"id": uuid.uuid4(), "company": company, "ae": ae, "sdr": sdr},
    )
    return company


async def _partner_rep(session) -> Actor:
    rep = await rep_actor(session)
    await _grant(session, rep.user_id)
    return Actor(user_id=rep.user_id, email=rep.email, name="Shahruk", role="ae", capabilities=frozenset({workspace.CAPABILITY}))


async def test_partner_prospects_are_the_people_at_partner_accounts_and_mine_is_the_partner_owner(api, db_session):
    shahruk, sales_rep = await _partner_rep(db_session), await rep_actor(db_session)
    partner = await _partner_company(db_session, "Infosys", ae=shahruk.user_id)
    other_partner = await _partner_company(db_session, "Wipro")
    sales = await make_account(db_session, name="Acme", domain="acme-co.com", assigned_to_id=sales_rep.user_id)
    pia = await person(db_session, sales_rep, partner, "Pia", assigned_to_id=None)
    owen = await person(db_session, sales_rep, other_partner, "Owen", assigned_to_id=None)
    sam = await person(db_session, sales_rep, sales, "Sam")
    headers = bearer(token_for(shahruk.user_id, "ae"))

    listed = (await api.get("/api/v2/prospects", params={"origin": "all"}, headers={**headers, workspace.HEADER: "partner"})).json()
    assert {row["id"] for row in listed["items"]} == {str(pia), str(owen)}
    mine = (await api.get("/api/v2/prospects", params={"origin": "all", "mine": "true"}, headers={**headers, workspace.HEADER: "partner"})).json()
    assert [row["id"] for row in mine["items"]] == [str(pia)]
    assert mine["items"][0]["owner"]["id"] == str(shahruk.user_id)  # Partnerships' owner, not the contact's own (Sales')
    in_sales = (await api.get("/api/v2/prospects", params={"origin": "all"}, headers=bearer(token_for(sales_rep.user_id, "ae")))).json()
    assert str(sam) in {row["id"] for row in in_sales["items"]} and not {str(pia), str(owen)} & {row["id"] for row in in_sales["items"]}


async def test_each_workspace_has_its_own_templates(db_session):
    admin = await admin_actor(db_session)
    sales = await sequence_with(db_session, admin, [email_step()], name="Sales outbound")
    workspace.scope(db_session, workspace.PARTNER)
    partner = await sequence_with(db_session, admin, [email_step()], name="Partner intro")
    assert (await db_session.get(SequenceRecord, partner)).workspace == "partner"
    assert [row.name for row in await service.list_sequences(db_session, admin, "all")] == ["Partner intro"]
    try:
        await service.get(db_session, admin, sales)
        raise AssertionError("A sales template opened in Partnerships")
    except NotFound:
        pass
    default = await campaign.outreach_settings_module.default_sequence(db_session, admin)
    assert default.workspace == "partner" and default.name == "Beacon 19-day"
    workspace.scope(db_session, workspace.SALES)
    assert "Partner intro" not in {row.name for row in await service.list_sequences(db_session, admin, "all")}
    assert (await campaign.outreach_settings_module.default_sequence(db_session, admin)).workspace == "sales"


async def test_a_partner_rep_enrolls_their_partner_accounts_people_and_the_campaign_is_partnerships(db_session):
    shahruk = await _partner_rep(db_session)
    company = await _partner_company(db_session, "Infosys", ae=shahruk.user_id)
    pia = await person(db_session, await rep_actor(db_session), company, "Pia", assigned_to_id=None)
    workspace.scope(db_session, workspace.PARTNER)
    sequence = await sequence_with(db_session, await admin_actor(db_session), [email_step()], name="Partner intro")
    enrollment = await enrolled(db_session, shahruk, sequence, pia)
    assert enrollment.workspace == "partner" and enrollment.sender_id == shahruk.user_id
    assert (await draft_of(db_session, pia)).workspace == "partner"


async def test_someone_in_a_sales_campaign_cant_join_a_partner_one_and_the_rep_sees_whose(db_session):
    sales_rep = await rep_actor(db_session)
    shahruk = await _partner_rep(db_session)
    company = await _partner_company(db_session, "Infosys", ae=shahruk.user_id, sales_ae=sales_rep.user_id)
    pia = await person(db_session, sales_rep, company, "Pia")
    await enrolled(db_session, sales_rep, await sequence_with(db_session, sales_rep, [email_step()], name="Sales outbound"), pia)
    workspace.scope(db_session, workspace.PARTNER)
    partner = await sequence_with(db_session, await admin_actor(db_session), [email_step()], name="Partner intro")
    result = await enroll.enroll(db_session, shahruk, partner, EnrollIn(prospect_ids=[pia]))
    assert result.enrolled == 0 and result.skipped[0].reason == "In a Sales campaign: Ada Rep."


async def test_a_partner_deal_opening_ends_a_sales_campaign_to_that_account(db_session):
    rep = await rep_actor(db_session)
    company = await make_account(db_session, name="Infosys", domain="infosys-x.com", assigned_to_id=rep.user_id)
    pia = await person(db_session, rep, company, "Pia")
    enrollment = await enrolled(db_session, rep, await sequence_with(db_session, rep, [email_step()]), pia)
    assert await rules.stop_now(db_session, enrollment, {}) is None
    await make_deal(db_session, company, name="Infosys - partnership", stage="p_identified", workspace="partner", created_at=enrollment.enrolled_at + timedelta(minutes=1))
    assert await rules.stop_now(db_session, enrollment, {}) == "deal_opened"


async def _partner_drafts(session) -> tuple[Actor, uuid.UUID]:
    shahruk = await _partner_rep(session)
    company = await _partner_company(session, "Infosys", ae=shahruk.user_id)
    pia = await person(session, await rep_actor(session), company, "Pia", assigned_to_id=None)
    workspace.scope(session, workspace.PARTNER)
    sequence = await sequence_with(session, await admin_actor(session), [email_step()], name="Partner intro")
    await enrolled(session, shahruk, sequence, pia)
    workspace.scope(session, workspace.SALES)
    return shahruk, pia


async def test_partner_drafts_wait_for_partnerships_own_drafter_and_never_go_to_the_sales_one(db_session, monkeypatch):
    _, pia = await _partner_drafts(db_session)
    sales_rep = await rep_actor(db_session)
    sam = await person(db_session, sales_rep, await make_account(db_session, name="Acme", domain="acme-q.com", assigned_to_id=sales_rep.user_id), "Sam")
    await enrolled(db_session, sales_rep, await sequence_with(db_session, sales_rep, [email_step()]), sam)
    await set_slot(db_session)
    assert await drafter.plan(db_session, soon(), allowed=True) == 1
    assert (await draft_of(db_session, pia)).drafting_run_id is None
    assert (await draft_of(db_session, sam)).drafting_run_id is not None

    await wire_agents(db_session, "partner.outreach_drafter")
    assert await drafter.plan(db_session, soon(), allowed=True) == 1
    draft = await draft_of(db_session, pia)
    run = await db_session.get(StudioRunRecord, draft.drafting_run_id)
    assert run.job_slot == "partner.outreach_drafter"
    db_session.add_all([
        LibraryItemRecord(id=uuid.uuid4(), motion=motion, tab=tab, row=2, name=name, link=f"https://example.com/{name}", status="Live", audience="Both", row_hash=name, first_seen_at=NOW, updated_at=NOW)
        for motion, tab, name in (("M3", "Partners", "SI partner suite"), ("M1", "IAS (M1)", "Enterprise deck"))
    ])  # fmt: skip
    await db_session.flush()
    data = json.loads((await drafter.build(db_session, run, soon()))["data"])
    assert data["workspace"] == "partner" and [row["name"] for row in data["sales_library"]] == ["SI partner suite"]
    assert data["beacon_facts"] == [] and data["proof_points"] == []


async def test_a_reply_to_a_partner_campaign_goes_to_partnerships_reply_agent_only(db_session, monkeypatch):
    _, pia = await _partner_drafts(db_session)
    enrollment = await db_session.scalar(select(EnrollmentRecord).where(EnrollmentRecord.contact_id == pia))
    await wire_agents(db_session, "reply_agent")
    assert await replies.reply_slot(db_session, enrollment.id) is None
    await wire_agents(db_session, "partner.reply_agent")
    assert (await replies.reply_slot(db_session, enrollment.id)).key == "partner.reply_agent"


async def test_assigning_a_partner_account_asks_its_partner_ae_to_start_a_campaign_in_partnerships(db_session):
    admin = await admin_actor(db_session)
    shahruk = await _partner_rep(db_session)
    company = await make_account(db_session, name="Northwind", domain="northwind-p.com")
    await person(db_session, admin, company, "Nia", assigned_to_id=None)
    partner_sdr = await make_user(db_session, role="sdr", name="Pat")
    await _grant(db_session, partner_sdr)  # a partner account leaves the backlog with a Partnerships SDR too
    row = await _row(db_session, "northwind-p.com", company_id=company, assigned_sdr_id=partner_sdr)
    await backlog.assign(db_session, admin, {"partner"}, [row.id], shahruk.user_id, NOW)
    task = (await db_session.execute(select(tasks).where(tasks.c.recommended_action == START_ACTION, tasks.c.entity_id == company))).one()
    assert task.assigned_to_id == shahruk.user_id and task.workspace == "partner"
    assert (await campaign.starts_for(db_session, shahruk, shahruk.user_id))[0] == []
    workspace.scope(db_session, workspace.PARTNER)
    assert [start.company_name for start in (await campaign.starts_for(db_session, shahruk, shahruk.user_id))[0]] == ["Northwind"]
    assert await page.count_for(db_session, shahruk, None, NOW) == 1


async def test_partnerships_review_and_send_lists_only_partner_drafts(db_session):
    shahruk, pia = await _partner_drafts(db_session)
    sales_company = await make_account(db_session, name="Acme", domain="acme-r.com", assigned_to_id=shahruk.user_id)
    sam = await person(db_session, shahruk, sales_company, "Sam")
    await enrolled(db_session, shahruk, await sequence_with(db_session, shahruk, [email_step()]), sam)
    for draft in (await draft_of(db_session, pia), await draft_of(db_session, sam)):
        draft.body = "Hello"
    await db_session.flush()

    sales_view = json.dumps((await page.build(db_session, shahruk, None, None, soon())).model_dump(mode="json"))
    workspace.scope(db_session, workspace.PARTNER)
    partner_view = json.dumps((await page.build(db_session, shahruk, None, None, soon())).model_dump(mode="json"))
    assert "Pia" in partner_view and "Sam" not in partner_view
    assert "Pia" not in sales_view and "Sam" in sales_view


async def test_partner_runs_dispatch_to_the_partner_agents(db_session, monkeypatch):
    _, pia = await _partner_drafts(db_session)
    await wire_agents(db_session, "partner.outreach_drafter")
    monkeypatch.setattr(runs, "schedule_allowed", lambda: True)
    assert await drafter.plan(db_session, soon(), allowed=True) == 1
    studio = FakeStudio()
    await runs.tick(db_session, studio, soon())
    workflow, payload = studio.started[-1]
    assert workflow == "agent-partner.outreach_drafter" and json.loads(payload["data"])["workspace"] == "partner"


def test_the_library_sheets_partner_tab_is_partnerships_collateral():
    assert parsing.motion_of_tab("Partners") == "M3" and parsing.motion_of_tab("Partner collateral (M5)") == "M5" and parsing.motion_of_tab("Archive") is None


async def test_partner_outreach_ships_with_whats_new_and_a_simulation(db_session):
    release = (await db_session.execute(text("SELECT notes_by_persona, simulation_personas FROM release WHERE version = 'v4.26-p-outreach'"))).one()
    assert set(release.notes_by_persona) == {"partner", "admin"} and release.simulation_personas == {"partner-review-send": ["partner"]}
    slot = await db_session.get(StudioJobSlotRecord, "partner.outreach_drafter")
    assert slot is not None and not slot.enabled


async def test_an_open_partner_deal_holds_a_sales_campaign_at_its_account_and_says_it_is_partnerships(db_session):
    rep = await rep_actor(db_session)
    company = await make_account(db_session, name="Devsinc", domain="devsinc-x.com", assigned_to_id=rep.user_id)
    sam = await person(db_session, rep, company, "Sam")
    sequence = await sequence_with(db_session, rep, [email_step()])
    deal = await make_deal(db_session, company, name="Devsinc - Partnership", stage="p_identified", workspace="partner")
    held = await enroll.enroll(db_session, rep, sequence, EnrollIn(prospect_ids=[sam]))
    assert held.enrolled == 0 and held.skipped[0].reason == "Their account has an open deal (Devsinc - Partnership, in Partnerships)."
    await db_session.execute(text("UPDATE deals SET stage = 'p_lost' WHERE id = :id"), {"id": deal})
    assert (await enroll.enroll(db_session, rep, sequence, EnrollIn(prospect_ids=[sam]))).enrolled == 1
