"""A Partnerships run never makes a deal at Sales' Demo scheduled, and Sales' run is unchanged (the four "Demo scheduled" deals on the partner board, 10 Nov)."""
from __future__ import annotations

import json
import uuid
from datetime import timedelta

from sqlalchemy import func, select, text

from gtm.modules.dealcycle import meetings
from gtm.modules.deals.models import DealRecord
from gtm.platform import workspace
from tests.gtm.factories import make_account
from tests.gtm.test_gtm_deal_cycle import NOW, _meeting_row, person, wired


async def _booked(session, *, space):
    ae = await person(session, "ae", "Ada")
    company = await make_account(session, name="Beeline", domain=f"beeline{uuid.uuid4().hex[:5]}.example", assigned_to_id=ae.user_id)
    await wired(session)
    meeting_id = await _meeting_row(session, title="Beeline intro", company_id=company, scheduled_at=NOW + timedelta(days=2), status="scheduled", external_source="google_calendar",
                                    external_source_id=f"gcal:{uuid.uuid4().hex[:8]}", attendees=json.dumps([{"email": "dana@beeline.example", "name": "Dana"}]), workspace=space, meeting_type="demo")  # fmt: skip
    return company, meeting_id


async def _deals(session, company):
    return (await session.scalars(select(DealRecord).where(DealRecord.company_id == company).execution_options(**workspace.ALL_WORKSPACES))).all()


async def test_a_sales_meeting_still_makes_the_sales_deal(db_session):
    company, meeting_id = await _booked(db_session, space="sales")
    await meetings.scan_booked(db_session, NOW)
    (deal,) = await _deals(db_session, company)
    assert (deal.workspace, deal.stage) == ("sales", "demo_scheduled")
    assert (await db_session.execute(text("SELECT deal_id FROM meetings WHERE id = :id"), {"id": meeting_id})).scalar() == deal.id


async def test_a_partnerships_run_makes_no_deal_from_a_sales_meeting(db_session):
    company, _ = await _booked(db_session, space="sales")
    workspace.scope(db_session, workspace.PARTNER)
    try:
        await meetings.scan_booked(db_session, NOW)
    finally:
        workspace.scope(db_session, workspace.SALES)
    assert await _deals(db_session, company) == []


async def test_a_partnerships_run_makes_no_deal_even_from_a_partner_meeting_with_no_deal(db_session):
    company, _ = await _booked(db_session, space="partner")
    workspace.scope(db_session, workspace.PARTNER)
    try:
        await meetings.scan_booked(db_session, NOW)
        made = await db_session.scalar(select(func.count()).select_from(DealRecord).where(DealRecord.company_id == company))
    finally:
        workspace.scope(db_session, workspace.SALES)
    assert made == 0


async def test_the_sales_run_leaves_a_partner_meeting_alone(db_session):
    company, meeting_id = await _booked(db_session, space="partner")
    await meetings.scan_booked(db_session, NOW)
    assert await _deals(db_session, company) == []
    assert (await db_session.execute(text("SELECT deal_id FROM meetings WHERE id = :id"), {"id": meeting_id})).scalar() is None


async def test_an_account_with_a_sales_deal_and_no_partner_view_gets_no_partner_deal_from_a_partnerships_run(db_session):
    from tests.gtm.factories import make_deal

    company, meeting_id = await _booked(db_session, space="sales")
    sales = await make_deal(db_session, company, name="Beeline - Sales", stage="poc_done")
    await db_session.commit()
    workspace.scope(db_session, workspace.PARTNER)
    try:
        await meetings.scan_booked(db_session, NOW)
    finally:
        workspace.scope(db_session, workspace.SALES)
    assert [(d.id, d.workspace) for d in await _deals(db_session, company)] == [(sales, "sales")]
    assert (await db_session.execute(text("SELECT deal_id FROM meetings WHERE id = :id"), {"id": meeting_id})).scalar() is None
