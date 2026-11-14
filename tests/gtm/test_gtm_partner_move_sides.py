"""An account moves between Sales and Partnerships only when a person confirms it, and then lives on one side (A9b, Rakesh 15 Nov).

Each test seeds a Sales row and a partner row, and checks both directions: the confirmation is required, the old side's campaigns stop with a
reason (nothing deleted), open deals stay in their own workspace, the account has its history line, and Sales and Partnerships read it by its current side.
"""
from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import func, select, text

from gtm.modules.accounts.models import AccountStatusChange
from gtm.modules.accounts.models import CompanyWorkspaceRecord as W
from gtm.modules.analytics.accounts_view import accounts_view
from gtm.modules.analytics.journey_tables import touches
from gtm.modules.analytics.vocabulary import load_stages
from gtm.modules.deals.models import DealRecord
from gtm.modules.partner_accounts import reads as partner_reads
from gtm.modules.prospect_runs import queueing
from gtm.modules.sequences.models import EnrollmentRecord
from gtm.modules.sourcing import backlog, move_sides
from gtm.modules.sourcing import settings as sourcing_settings
from gtm.modules.sourcing.models import SourcingAccountRecord
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Unprocessable
from tests.gtm.factories import add_activity, insert_row, make_account, make_deal, make_prospect, make_user
from tests.gtm.sourcing_helpers import NOW
from tests.gtm.test_gtm_outreach import email_step, enrolled, person, rep_actor, sequence_with
from tests.gtm.test_gtm_partner_sourcing_flow import _grant, _row

pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
def _no_automatic_prospecting(monkeypatch):
    monkeypatch.setattr(queueing, "automatic_allowed", lambda: False)


async def _world(db_session):
    admin = await make_user(db_session, role="admin", name="Annie")
    actor = Actor(user_id=admin, email="annie@beacon.li", name="Annie", role="admin")
    sales_ae = await make_user(db_session, role="ae", name="Sandeep")
    shahrukh = await make_user(db_session, role="ae", name="Shahrukh Khan")
    anandraj = await make_user(db_session, role="ae", name="Anandraj Rao")
    bystander = await make_user(db_session, role="ae", name="Bystander")
    for who in (shahrukh, anandraj):
        await _grant(db_session, who, "partner_workspace")
    # A row that ends in Partnerships needs a partner SDR: Settings' default stands in for the one a move clears.
    partner_sdr = await make_user(db_session, role="sdr", name="Pat")
    await _grant(db_session, partner_sdr, "partner_workspace")
    await sourcing_settings.save_partner_sdr(db_session, admin, partner_sdr)
    return actor, admin, sales_ae, shahrukh, anandraj, bystander


async def _partner_account(db_session, owner, name="Northwind"):
    company = await make_account(db_session, name=name, domain=f"{name.lower()}.com")
    await insert_row(db_session, "company_workspace", company_id=company, workspace="partner", ae_id=owner, motion="M3", created_at=NOW, updated_at=NOW)
    row = await _row(db_session, f"{name.lower()}.com", company_id=company, name=name)
    return company, row


async def _campaign(db_session, rep, company, side):
    contact = await person(db_session, rep, company, "Pia")
    sequence = await sequence_with(db_session, rep, [email_step()])
    enrollment = await enrolled(db_session, rep, sequence, contact)
    await db_session.execute(text("UPDATE enrollments SET workspace = :w WHERE id = :id"), {"w": side, "id": enrollment.id})
    await db_session.execute(text("UPDATE outreach_draft SET workspace = :w WHERE enrollment_id = :id"), {"w": side, "id": enrollment.id})
    return contact, enrollment.id


async def test_a_partner_row_given_to_a_sales_ae_needs_the_confirmation_and_changes_nothing_without_it(db_session):
    actor, admin, sales_ae, shahrukh, *_ = await _world(db_session)
    company, row = await _partner_account(db_session, shahrukh)
    with pytest.raises(Conflict, match=r"Northwind will move to Sales \(it leaves Partnerships\)\. Continue\?"):
        await backlog.assign(db_session, actor, {"partner", "sales"}, [row.id], sales_ae, NOW)
    await db_session.refresh(row)
    assert (row.section, row.assigned_ae_id, row.motion) == ("partner", None, "M3")
    partner_row = await db_session.scalar(select(W).where(W.company_id == company))
    assert partner_row.status is None and partner_row.ae_id == shahrukh
    # A partner AE, or someone who works both sides (an admin), keeps it where it is: no confirmation, no move.
    assert await backlog.move_previews(db_session, {"partner"}, [row.id], shahrukh) == []
    assert await backlog.move_previews(db_session, {"partner"}, [row.id], admin) == []
    assert (await backlog.assign(db_session, actor, {"partner"}, [row.id], admin, NOW)).changed == 1
    await db_session.refresh(row)
    assert row.section == "partner"


async def test_a_sales_row_given_to_a_partner_person_needs_the_confirmation_and_one_sort_of_pick_never_moves_it(db_session):
    actor, admin, sales_ae, shahrukh, *_ = await _world(db_session)
    row = await _row(db_session, "plain.com", section="sales", company_id=await make_account(db_session, name="Plain", domain="plain.com"), name="Plain")
    with pytest.raises(Conflict, match=r"Plain will move to Partnerships \(it leaves Sales\)"):
        await backlog.assign(db_session, actor, {"sales"}, [row.id], shahrukh, NOW)
    await db_session.refresh(row)
    assert (row.section, row.assigned_ae_id) == ("sales", None)
    # A Sales AE takes it as always, and an admin (works both) does not move it.
    assert await backlog.move_previews(db_session, {"sales"}, [row.id], sales_ae) == []
    assert await backlog.move_previews(db_session, {"sales"}, [row.id], admin) == []


async def test_confirmed_move_to_sales_leaves_one_side_stops_partner_campaigns_keeps_deals_and_tells_the_leads(db_session):
    actor, admin, sales_ae, shahrukh, anandraj, bystander = await _world(db_session)
    rep = await rep_actor(db_session)
    company, row = await _partner_account(db_session, shahrukh)
    contact, enrollment_id = await _campaign(db_session, rep, company, "partner")
    deal = await make_deal(db_session, company, name="Northwind partner deal", stage="p_identified", workspace="partner")
    sales_deal = await make_deal(db_session, company, name="Northwind sales deal", stage="demo_done", workspace="sales")
    await db_session.flush()

    shown = (await backlog.move_previews(db_session, {"partner", "sales"}, [row.id], sales_ae))[0]
    assert (shown.to_side, shown.default_motion, shown.motions, shown.people, shown.open_campaigns) == ("sales", "M1", ["M1", "M2", "M4"], 1, 1)
    assert shown.open_drafts >= 1 and {(d.name, d.side) for d in shown.open_deals} == {("Northwind partner deal", "partner"), ("Northwind sales deal", "sales")}
    with pytest.raises(Unprocessable, match="M3 isn't one of them"):
        await backlog.assign(db_session, actor, {"partner", "sales"}, [row.id], sales_ae, NOW, confirm_move=True, move_motion="M3")

    done = await backlog.assign(db_session, actor, {"partner", "sales"}, [row.id], sales_ae, NOW, confirm_move=True, move_motion="M2")
    await db_session.refresh(row)
    assert done.changed == 1 and (row.section, row.motion, row.assigned_ae_id) == ("sales", "M2", sales_ae)

    closed = await db_session.scalar(select(W).where(W.company_id == company).execution_options(populate_existing=True))
    assert closed.status == "moved_to_sales" and closed.ae_id is None and "Moved to Sales by Annie" in closed.status_reason and "Shahrukh" in closed.status_reason
    enrollment = await db_session.get(EnrollmentRecord, enrollment_id, populate_existing=True)
    assert (enrollment.status, enrollment.stop_reason) == ("stopped", "moved_side")
    drafts = (await db_session.execute(text("SELECT status, count(*) FROM outreach_draft WHERE enrollment_id = :id GROUP BY status"), {"id": enrollment_id})).all()
    assert drafts and all(status == "discarded" for status, _ in drafts)  # stopped, not deleted
    assert await db_session.scalar(select(func.count()).select_from(DealRecord).where(DealRecord.id.in_([deal, sales_deal])).execution_options(**workspace.ALL_WORKSPACES)) == 2
    workspaces = dict((await db_session.execute(select(DealRecord.id, DealRecord.workspace).where(DealRecord.id.in_([deal, sales_deal])).execution_options(**workspace.ALL_WORKSPACES))).tuples().all())
    assert workspaces == {deal: "partner", sales_deal: "sales"}  # a deal never changes workspace by itself

    history = await db_session.scalar(select(AccountStatusChange).where(AccountStatusChange.company_id == company))
    assert history.reason.startswith(f"Moved to Sales by Annie on {NOW:%d %b %Y}, was M3") and (history.from_status, history.to_status) == ("Partnerships", "Sales")
    bells = (await db_session.execute(text("SELECT user_id, workspace, title FROM notifications WHERE type = 'account_moved_side'"))).all()
    assert {b.user_id for b in bells} == {shahrukh, anandraj} and all(b.workspace == "partner" for b in bells)
    assert bystander not in {b.user_id for b in bells}

    # One side: Partnerships' list no longer has it, and Sales' derivation counts it.
    workspace.scope(db_session, workspace.PARTNER)
    page = await partner_reads.page(db_session, partner_reads.Filters(), "name", 50, 0)
    assert page.total == 0


async def test_confirmed_move_to_partnerships_clears_sales_owners_stops_sales_campaigns_and_reopens_a_closed_partner_row(db_session):
    actor, admin, sales_ae, shahrukh, anandraj, _ = await _world(db_session)
    rep = await rep_actor(db_session)
    company = await make_account(db_session, name="Plain", domain="plain.com", assigned_to_id=rep.user_id, sdr_id=rep.user_id)
    row = await _row(db_session, "plain.com", section="sales", company_id=company, name="Plain")
    contact, enrollment_id = await _campaign(db_session, rep, company, "sales")
    sales_deal = await make_deal(db_session, company, name="Plain deal", stage="demo_done", workspace="sales")
    await db_session.flush()
    # It was once a partner account that moved to Sales: the closed row opens again.
    await insert_row(db_session, "company_workspace", company_id=company, workspace="partner", status="moved_to_sales", status_reason="old", created_at=NOW, updated_at=NOW)

    shown = (await backlog.move_previews(db_session, {"sales"}, [row.id], shahrukh))[0]
    assert (shown.to_side, shown.default_motion) == ("partner", "M3") and [d.name for d in shown.open_deals] == ["Plain deal"]
    done = await backlog.assign(db_session, actor, {"sales"}, [row.id], shahrukh, NOW, confirm_move=True)
    await db_session.refresh(row)
    assert done.changed == 1 and (row.section, row.motion, row.assigned_ae_id) == ("partner", "M3", shahrukh)

    owners = (await db_session.execute(text("SELECT assigned_to_id, sdr_id FROM companies WHERE id = :id"), {"id": company})).one()
    assert (owners.assigned_to_id, owners.sdr_id) == (None, None)
    reopened = await db_session.scalar(select(W).where(W.company_id == company).execution_options(populate_existing=True))
    assert reopened.status is None and reopened.ae_id == shahrukh
    enrollment = await db_session.get(EnrollmentRecord, enrollment_id, populate_existing=True)
    assert (enrollment.status, enrollment.stop_reason) == ("stopped", "moved_side")
    deal_side = await db_session.scalar(select(DealRecord.workspace).where(DealRecord.id == sales_deal).execution_options(**workspace.ALL_WORKSPACES))
    assert deal_side == "sales"
    history = await db_session.scalar(select(AccountStatusChange).where(AccountStatusChange.company_id == company))
    assert history.reason.startswith(f"Moved to Partnerships by Annie on {NOW:%d %b %Y}, was M1")
    # Leaving Sales for Partnerships tells nobody: only something leaving Partnerships does.
    assert await db_session.scalar(text("SELECT count(*) FROM notifications WHERE type = 'account_moved_side'")) == 0


async def test_analytics_follow_the_current_side_so_a_past_weeks_counts_move_with_the_account(db_session):
    """Attribution is read at the time of the question, by the account's current side. So the past week's figures change when an account moves: the
    activity of last week is Sales' while it is a Sales account and Partnerships' after it goes there. This is the answer DONE-a9b gives Rakesh."""
    actor, admin, sales_ae, shahrukh, *_ = await _world(db_session)
    rep = await rep_actor(db_session)
    stages = await load_stages(db_session)
    sales_company = await make_account(db_session, name="Salesco", domain="salesco.com", assigned_to_id=rep.user_id)
    mover = await make_account(db_session, name="Mover", domain="mover.com", assigned_to_id=rep.user_id)
    partner_company, _ = await _partner_account(db_session, shahrukh, "Partnerco")
    for company in (sales_company, mover, partner_company):
        contact = await make_prospect(db_session, company)
        await add_activity(db_session, type="call", medium="call", contact_id=contact, created_by_id=rep.user_id, created_at=NOW - timedelta(days=9))
    row = await _row(db_session, "mover.com", section="sales", company_id=mover, name="Mover")

    async def figures():
        out = {}
        for side in (workspace.SALES, workspace.PARTNER):
            workspace.scope(db_session, side)
            out[side] = (
                (await accounts_view(db_session, stages, reps=[], geographies=set())).total,
                await db_session.scalar(select(func.count()).select_from(touches)),
            )
        return out

    before = await figures()
    assert before == {"sales": (2, 2), "partner": (1, 1)}  # Salesco and Mover in Sales; Partnerco alone in Partnerships
    workspace.scope(db_session, workspace.SALES)
    await backlog.assign(db_session, actor, {"sales"}, [row.id], shahrukh, NOW, confirm_move=True)
    after = await figures()
    assert after == {"sales": (1, 1), "partner": (2, 2)}  # one account and its last-week call moved from Sales' figures to Partnerships': no double count, nothing left behind

    # And back: put on the backlog again (the move itself only runs from the backlog), a Sales AE on that partner row, confirmed, returns it, and the figures return.
    await db_session.execute(text("UPDATE sourcing_accounts SET status = 'approved', assigned_ae_id = NULL WHERE id = :id"), {"id": row.id})
    await db_session.refresh(row)
    workspace.scope(db_session, workspace.SALES)
    await backlog.assign(db_session, actor, {"partner", "sales"}, [row.id], sales_ae, NOW, confirm_move=True)
    assert await figures() == before


async def test_sales_figures_are_unchanged_when_nothing_moves(db_session):
    actor, admin, sales_ae, *_ = await _world(db_session)
    rep = await rep_actor(db_session)
    company = await make_account(db_session, name="Plain", domain="plain.com")
    row = await _row(db_session, "plain.com", section="sales", company_id=company, name="Plain")
    stages = await load_stages(db_session)
    total = (await accounts_view(db_session, stages, reps=[], geographies=set())).total
    assert (await backlog.assign(db_session, actor, {"sales"}, [row.id], sales_ae, NOW)).changed == 1
    assert (await accounts_view(db_session, stages, reps=[], geographies=set())).total == total
    await db_session.refresh(row)
    assert row.section == "sales" and await db_session.scalar(text("SELECT count(*) FROM account_status_history")) == 0
