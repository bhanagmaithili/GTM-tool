"""A partner meeting on a partner account makes the partner deal by itself (Rakesh, 14 Nov 2026); Sales' run is unchanged.

Since 10 Nov a Partnerships run made no deal at all, because it was making Sales' "Demo scheduled" deals from Sales meetings (the four on the partner board).
Now a partner run reads only partner meetings, never makes a Sales-stage deal, and a Sales deal on the same company is not a reason to hold back.
"""
from __future__ import annotations

import json
import uuid
from datetime import timedelta

from sqlalchemy import func, select, text

from gtm.modules.dealcycle import meetings, notes, tick
from gtm.modules.dealcycle.models import MeetingStateRecord
from gtm.modules.deals.models import DealRecord
from gtm.modules.sourcing.models import StudioJobSlotRecord
from gtm.platform import workspace
from tests.gtm.factories import insert_row, make_account, make_deal
from tests.gtm.test_gtm_deal_cycle import NOW, _meeting_row, person, wired


async def _scene(session, *, space, partner_account=True):
    sales_ae = await person(session, "ae", "Ada")
    partner_ae = await person(session, "ae", "Pia")
    partner_sdr = await person(session, "sdr", "Sam")
    company = await make_account(session, name="Beeline", domain=f"beeline{uuid.uuid4().hex[:5]}.example", assigned_to_id=sales_ae.user_id)
    if partner_account:
        await insert_row(session, "company_workspace", company_id=company, workspace="partner", ae_id=partner_ae.user_id, sdr_id=partner_sdr.user_id, created_at=NOW, updated_at=NOW)
    await wired(session)
    meeting_id = await _meeting_at(session, company, space, NOW + timedelta(days=2))
    return company, meeting_id, sales_ae, partner_ae, partner_sdr


async def _meeting_at(session, company, space, when, title="Beeline intro"):
    return await _meeting_row(session, title=title, company_id=company, scheduled_at=when, status="scheduled", external_source="google_calendar", external_source_id=f"gcal:{uuid.uuid4().hex[:8]}",
                              attendees=json.dumps([{"email": "dana@beeline.example", "name": "Dana"}]), workspace=space, meeting_type="demo")  # fmt: skip


async def _deals(session, company):
    return (await session.scalars(select(DealRecord).where(DealRecord.company_id == company).order_by(DealRecord.created_at).execution_options(**workspace.ALL_WORKSPACES))).all()


async def _partner_run(session, work):
    workspace.scope(session, workspace.PARTNER)
    try:
        return await work()
    finally:
        workspace.scope(session, workspace.SALES)


async def _linked(session, meeting_id):
    return (await session.execute(text("SELECT deal_id FROM meetings WHERE id = :id"), {"id": meeting_id})).scalar()


async def test_a_sales_meeting_still_makes_the_sales_deal(db_session):
    company, meeting_id, sales_ae, *_ = await _scene(db_session, space="sales", partner_account=False)
    await meetings.scan_booked(db_session, NOW)
    (deal,) = await _deals(db_session, company)
    assert (deal.workspace, deal.stage, deal.assigned_to_id) == ("sales", "demo_scheduled", sales_ae.user_id)
    assert await _linked(db_session, meeting_id) == deal.id


async def test_a_sales_meeting_never_makes_a_partner_deal(db_session):
    company, meeting_id, sales_ae, *_ = await _scene(db_session, space="sales")  # the company is a partner account too
    await _partner_run(db_session, lambda: meetings.scan_booked(db_session, NOW))
    assert await _deals(db_session, company) == []
    assert await _linked(db_session, meeting_id) is None
    await meetings.scan_booked(db_session, NOW)  # Sales' own run makes the Sales deal, at the Sales stage, for the Sales owner
    (deal,) = await _deals(db_session, company)
    assert (deal.workspace, deal.stage, deal.assigned_to_id) == ("sales", "demo_scheduled", sales_ae.user_id)


async def test_a_partner_meeting_makes_one_partner_deal_with_the_partner_owners(db_session):
    company, meeting_id, sales_ae, partner_ae, partner_sdr = await _scene(db_session, space="partner")
    await meetings.scan_booked(db_session, NOW)  # Sales' run leaves a partner meeting alone
    assert await _deals(db_session, company) == [] and await _linked(db_session, meeting_id) is None
    await _partner_run(db_session, lambda: meetings.scan_booked(db_session, NOW))
    (deal,) = await _deals(db_session, company)
    assert (deal.workspace, deal.stage) == ("partner", "p_first_meeting_scheduled")
    assert (deal.assigned_to_id, deal.sdr_id) == (partner_ae.user_id, partner_sdr.user_id) and sales_ae.user_id not in (deal.assigned_to_id, deal.sdr_id)
    assert await _linked(db_session, meeting_id) == deal.id
    history = (await db_session.execute(text("SELECT from_stage, to_stage FROM deal_stage_history WHERE deal_id = :d"), {"d": deal.id})).all()
    assert [tuple(row) for row in history] == [(None, "p_first_meeting_scheduled")]


async def test_a_second_partner_meeting_attaches_to_the_deal_and_makes_no_second(db_session):
    company, first, *_ = await _scene(db_session, space="partner")
    await _partner_run(db_session, lambda: meetings.scan_booked(db_session, NOW))
    second = await _meeting_at(db_session, company, "partner", NOW + timedelta(days=5), title="Beeline follow-up")
    await _partner_run(db_session, lambda: meetings.scan_booked(db_session, NOW + timedelta(hours=1)))
    (deal,) = await _deals(db_session, company)
    assert await _linked(db_session, second) == deal.id and await _linked(db_session, first) == deal.id
    assert (await db_session.get(MeetingStateRecord, second)).is_first is False


async def test_a_sales_deal_on_the_same_company_does_not_block_the_partner_deal(db_session):
    company, meeting_id, sales_ae, partner_ae, _ = await _scene(db_session, space="partner")
    sales_deal = await make_deal(db_session, company, name="Beeline - Sales", stage="poc_done", assigned_to_id=sales_ae.user_id)
    await db_session.commit()
    await _partner_run(db_session, lambda: meetings.scan_booked(db_session, NOW))
    deals = await _deals(db_session, company)
    assert sorted((d.workspace, d.stage) for d in deals) == [("partner", "p_first_meeting_scheduled"), ("sales", "poc_done")]
    partner = next(d for d in deals if d.workspace == "partner")
    assert partner.assigned_to_id == partner_ae.user_id and await _linked(db_session, meeting_id) == partner.id != sales_deal


async def test_a_partner_account_with_no_partner_ae_gets_no_deal(db_session):
    company, meeting_id, *_ = await _scene(db_session, space="partner")
    await db_session.execute(text("UPDATE company_workspace SET ae_id = NULL WHERE company_id = :c"), {"c": company})
    await _partner_run(db_session, lambda: meetings.scan_booked(db_session, NOW))
    assert await _deals(db_session, company) == [] and await _linked(db_session, meeting_id) is None


async def test_a_held_meeting_moves_the_partner_deal_to_meeting_done_with_no_sales_qualification(db_session):
    company, meeting_id, *_ = await _scene(db_session, space="partner")
    await _partner_run(db_session, lambda: meetings.scan_booked(db_session, NOW))
    (deal,) = await _deals(db_session, company)
    state = await db_session.get(MeetingStateRecord, meeting_id)
    assert state.is_first
    await _partner_run(db_session, lambda: notes.take(db_session, state, deal, "They liked it and want a pilot scoped. Next: send the pilot outline.", "pasted", None, NOW + timedelta(days=3)))
    await db_session.refresh(deal)
    assert deal.stage == "p_first_meeting_done"
    from gtm.modules.dealcycle.models import DealStateRecord

    cycle = await db_session.get(DealStateRecord, deal.id)
    assert cycle is None or cycle.qualified_status is None


async def test_a_sales_notes_check_leaves_a_partner_meeting_waiting(db_session):
    company, meeting_id, *_ = await _scene(db_session, space="partner")
    await _partner_run(db_session, lambda: meetings.scan_booked(db_session, NOW))
    await notes.check(db_session, None, NOW + timedelta(days=2, hours=3))  # Sales' own pass, once the meeting has ended
    assert (await db_session.get(MeetingStateRecord, meeting_id)).notes_state == "waiting"


async def test_the_partner_pass_makes_a_deal_only_once_the_partner_deal_assistant_is_ready(db_session):
    company, *_ = await _scene(db_session, space="partner")
    await tick.partner_pass(db_session, NOW, {})
    assert await _deals(db_session, company) == []  # the partner deal assistant is off: nothing is turned on by this
    slot = await db_session.get(StudioJobSlotRecord, "partner.deal_cycle")
    slot.studio_id, slot.webhook_sealed, slot.enabled = "agent-partner", "sealed", True
    await db_session.flush()
    results: dict = {}
    await tick.partner_pass(db_session, NOW, results)
    assert [d.workspace for d in await _deals(db_session, company)] == ["partner"]
    assert workspace.current(db_session) == workspace.SALES
    assert await db_session.scalar(select(func.count()).select_from(DealRecord).where(DealRecord.company_id == company)) == 0  # Sales sees none of it
