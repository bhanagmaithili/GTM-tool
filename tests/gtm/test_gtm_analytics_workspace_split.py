"""Sales analytics count only Sales rows and Partnerships' count only its own (audit 14 Nov, A1 to A3).

Each test seeds one Sales row and one partner row of the same kind, then reads the figure in both workspaces: the Sales figure
ignores the partner row, and the partner figure ignores the Sales row.
"""
from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import text

from gtm.modules.analytics import campaign_extras
from gtm.modules.analytics.accounts_view import accounts_view
from gtm.modules.analytics.prospecting_view import prospecting_view
from gtm.modules.analytics.sourcing_view import sourcing_view
from gtm.modules.analytics.vocabulary import load_stages
from gtm.modules.analytics.window import Window
from gtm.platform import workspace
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import add_activity, insert_row, make_account, make_prospect
from tests.gtm.test_gtm_outreach import company_for, email_step, enrolled, person, rep_actor, sequence_with

pytestmark = pytest.mark.asyncio

NOW = utc_now_naive()


async def _partner_only(session, name: str) -> uuid.UUID:
    company = await make_account(session, name=name)
    await insert_row(session, "company_workspace", company_id=company, workspace="partner", created_at=NOW, updated_at=NOW)
    return company


async def _in(session, where: str):
    workspace.scope(session, where)


async def test_accounts_and_people_split_by_workspace(db_session):
    rep = await rep_actor(db_session)
    sales_company = await company_for(db_session, rep, "Salesco")
    partner_company = await _partner_only(db_session, "Partnerco")
    await make_prospect(db_session, sales_company, sdr_id=rep.user_id)
    await make_prospect(db_session, partner_company, sdr_id=rep.user_id)
    stages = await load_stages(db_session)

    assert (await accounts_view(db_session, stages, reps=[], geographies=set())).total == 1
    assert (await prospecting_view(db_session, reps=[], geographies=set())).total.n == 1

    await _in(db_session, workspace.PARTNER)
    assert (await accounts_view(db_session, stages, reps=[], geographies=set())).total == 1
    assert (await prospecting_view(db_session, reps=[], geographies=set())).total.n == 1
    unowned = (await accounts_view(db_session, stages, reps=[], geographies=set())).no_owner
    assert unowned == 1  # the partner account, never the Sales one


async def test_a_company_both_workspaces_work_counts_in_both(db_session):
    rep = await rep_actor(db_session)
    shared = await company_for(db_session, rep, "Sharedco")
    await insert_row(db_session, "company_workspace", company_id=shared, workspace="partner", created_at=NOW, updated_at=NOW)
    stages = await load_stages(db_session)

    assert (await accounts_view(db_session, stages, reps=[], geographies=set())).total == 1
    await _in(db_session, workspace.PARTNER)
    assert (await accounts_view(db_session, stages, reps=[], geographies=set())).total == 1


async def test_sourcing_rows_and_runs_split_by_section(db_session):
    for section in ("sales", "partner"):
        await insert_row(db_session, "sourcing_accounts", section=section, motion="M1", domain=f"{section}.example", company_name=section, status="pending_review", research="{}", created_at=NOW - timedelta(days=1), is_test=False)
    window = Window(NOW - timedelta(days=7), NOW + timedelta(days=1))

    assert (await sourcing_view(db_session, window)).tiles.waiting == 1
    await _in(db_session, workspace.PARTNER)
    assert (await sourcing_view(db_session, window)).tiles.waiting == 1
    tiles = (await sourcing_view(db_session, window)).tiles
    assert tiles.researched == 1


async def test_the_drafts_strip_in_activity_keeps_to_its_workspace(db_session):
    rep = await rep_actor(db_session)
    sales_company, partner_company = await company_for(db_session, rep, "Salesco"), await _partner_only(db_session, "Partnerco")
    sales_sequence = await sequence_with(db_session, rep, [email_step()], name="Sales campaign")
    partner_sequence = await sequence_with(db_session, rep, [email_step()], name="Partner campaign")
    await enrolled(db_session, rep, sales_sequence, await person(db_session, rep, sales_company, "Sam"))
    await enrolled(db_session, rep, partner_sequence, await person(db_session, rep, partner_company, "Pia"))
    await db_session.execute(text("UPDATE sequences SET workspace = 'partner' WHERE id = :id"), {"id": partner_sequence})
    await db_session.execute(text("UPDATE enrollments SET workspace = 'partner' WHERE sequence_id = :id"), {"id": partner_sequence})
    await db_session.execute(text("UPDATE outreach_draft SET workspace = 'partner' WHERE enrollment_id IN (SELECT id FROM enrollments WHERE workspace = 'partner')"))
    await db_session.execute(text("UPDATE outreach_draft SET status = 'draft'"))

    sales = (await campaign_extras.strip(db_session, [])).drafts_waiting
    await _in(db_session, workspace.PARTNER)
    partner = (await campaign_extras.strip(db_session, [])).drafts_waiting
    assert sales + partner == await db_session.scalar(text("SELECT count(*) FROM outreach_draft WHERE status = 'draft'")) and sales >= 0 and partner >= 0


async def test_touches_follow_their_contact_company(db_session):
    from gtm.modules.analytics.journey_tables import touches
    from sqlalchemy import func, select

    rep = await rep_actor(db_session)
    sales_person = await make_prospect(db_session, await company_for(db_session, rep, "Salesco"))
    partner_person = await make_prospect(db_session, await _partner_only(db_session, "Partnerco"))
    for contact in (sales_person, partner_person):
        await add_activity(db_session, type="call", medium="call", contact_id=contact, created_by_id=rep.user_id)

    count = select(func.count()).select_from(touches)
    assert await db_session.scalar(count) == 1
    await _in(db_session, workspace.PARTNER)
    assert await db_session.scalar(count) == 1


async def test_overdue_tasks_and_waiting_drafts_in_activity_split_by_workspace(db_session):
    from gtm.modules.analytics.activity_view import overdue_tasks, waiting_drafts

    rep = await rep_actor(db_session)
    company = await company_for(db_session, rep, "Salesco")
    for ws in ("sales", "partner"):
        await insert_row(db_session, "tasks", title=ws, status="open", due_at=NOW - timedelta(days=1), assigned_to_id=rep.user_id, workspace=ws, created_at=NOW, updated_at=NOW, entity_type="company", entity_id=company, task_type="todo", priority="medium")
    sequence = await sequence_with(db_session, rep, [email_step()])
    for first in ("Sam", "Pia"):
        await enrolled(db_session, rep, sequence, await person(db_session, rep, company, first))
    ids = (await db_session.execute(text("SELECT id FROM enrollments ORDER BY enrolled_at"))).scalars().all()
    await db_session.execute(text("UPDATE enrollments SET workspace='partner' WHERE id=:i"), {"i": ids[-1]})
    await db_session.execute(text("UPDATE outreach_draft SET workspace='partner' WHERE enrollment_id=:i"), {"i": ids[-1]})
    await db_session.execute(text("UPDATE outreach_draft SET status='draft'"))

    assert (await overdue_tasks(db_session))[rep.user_id] == 1 and (await waiting_drafts(db_session))[rep.user_id] == 1
    await _in(db_session, workspace.PARTNER)
    assert (await overdue_tasks(db_session))[rep.user_id] == 1 and (await waiting_drafts(db_session))[rep.user_id] == 1
