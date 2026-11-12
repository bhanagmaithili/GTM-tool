"""Partnerships gap 6: a partner account that never went through Assign AE (partner import) still gets its Start campaign task."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import select, text

from gtm.modules.outreach import campaign, partner_starts, tick
from gtm.modules.outreach.system_tasks import tasks
from gtm.modules.outreach.vocabulary import START_ACTION
from gtm.modules.sequences.models import EnrollmentRecord
from tests.gtm.factories import make_account, make_prospect, make_user
from tests.gtm.test_gtm_outreach import admin_actor, email_step, sequence_with

NOW = datetime(2026, 11, 12, 10, 0)


async def _partner(db, *, ae, sales_ae=None, sales_sdr=None, status=None, **columns) -> uuid.UUID:
    company = await make_account(db, name="Infosys", assigned_to_id=sales_ae, sdr_id=sales_sdr, **columns)
    await db.execute(
        text("INSERT INTO company_workspace (id, company_id, workspace, ae_id, status, created_at, updated_at) VALUES (:id, :company, 'partner', :ae, :status, now(), now())"),
        {"id": uuid.uuid4(), "company": company, "ae": ae, "status": status},
    )
    return company


async def _open(db) -> list:
    return list((await db.execute(select(tasks).where(tasks.c.recommended_action == START_ACTION, tasks.c.status == "open"))).all())


async def _enroll(db, person_id, rep) -> None:
    sequence = await sequence_with(db, await admin_actor(db), [email_step()], name=f"Seq {uuid.uuid4().hex[:4]}")
    db.add(EnrollmentRecord(id=uuid.uuid4(), contact_id=person_id, sequence_id=sequence, workspace="partner", enrolled_by=rep, sender_id=rep, enrolled_at=NOW, status="active"))
    await db.flush()


async def test_a_partner_imported_account_with_ready_people_gets_one_start_task_and_never_two(db_session):
    ae = await make_user(db_session)
    company = await _partner(db_session, ae=ae)
    await make_prospect(db_session, company, first_name="Pia", prospect_status="ready", do_not_contact=False)
    await make_prospect(db_session, company, first_name="Raw", prospect_status="new", do_not_contact=False)
    await make_prospect(db_session, company, first_name="Dnc", prospect_status="ready", do_not_contact=True)
    assert await partner_starts.sweep(db_session, NOW) == 1
    assert await partner_starts.sweep(db_session, NOW) == 0
    [task] = await _open(db_session)
    assert (task.workspace, task.assigned_to_id, task.entity_id, task.system_key, task.action_payload) == ("partner", ae, company, f"start_campaign:{company}:{ae}", {})
    assert task.title == "Start campaign for Infosys" and "Pia" in task.description and "Raw" not in task.description and "Dnc" not in task.description
    assert (await tick.run(db_session, NOW, allowed=False))["partner_starts_added"] == 0


async def test_nothing_is_added_when_a_task_is_open_or_was_closed_already(db_session):
    ae = await make_user(db_session)
    company = await _partner(db_session, ae=ae)
    await make_prospect(db_session, company, prospect_status="ready", do_not_contact=False)
    assert await partner_starts.sweep(db_session, NOW) == 1
    await db_session.execute(text("UPDATE tasks SET status = 'dismissed'"))
    assert await partner_starts.sweep(db_session, NOW) == 0 and await _open(db_session) == []


async def test_nothing_is_added_when_everyone_ready_is_in_a_campaign(db_session):
    ae = await make_user(db_session)
    company = await _partner(db_session, ae=ae)
    pia = await make_prospect(db_session, company, prospect_status="ready", do_not_contact=False)
    await _enroll(db_session, pia, ae)
    assert await partner_starts.sweep(db_session, NOW) == 0


async def test_nothing_is_added_for_an_account_sales_works_or_that_is_gone_or_held_or_has_an_inactive_ae(db_session):
    ae, inactive = await make_user(db_session), await make_user(db_session, is_active=False)
    sales = await make_user(db_session)
    cases = [
        await _partner(db_session, ae=ae, sales_ae=sales), await _partner(db_session, ae=ae, sales_sdr=sales), await _partner(db_session, ae=inactive), await _partner(db_session, ae=None),
        await _partner(db_session, ae=ae, deleted_at=NOW - timedelta(days=1)), await _partner(db_session, ae=ae, status="not_a_fit"), await _partner(db_session, ae=ae, status="dnd"), await _partner(db_session, ae=ae, account_status="not_a_fit"),
    ]
    for company in cases:
        await make_prospect(db_session, company, prospect_status="ready", do_not_contact=False)
    assert await partner_starts.sweep(db_session, NOW) == 0 and await _open(db_session) == []


async def test_the_task_closes_by_the_existing_close_done_once_everyone_is_enrolled(db_session):
    ae = await make_user(db_session)
    company = await _partner(db_session, ae=ae)
    pia = await make_prospect(db_session, company, first_name="Pia", prospect_status="ready", do_not_contact=False)
    assert await partner_starts.sweep(db_session, NOW) == 1
    await _enroll(db_session, pia, ae)
    assert await campaign.close_done(db_session, NOW) == 1 and await _open(db_session) == []
    assert await partner_starts.sweep(db_session, NOW) == 0


async def test_the_sweep_is_capped_per_tick_and_an_error_never_stops_the_minute(db_session, monkeypatch):
    ae = await make_user(db_session)
    monkeypatch.setattr(partner_starts, "CAP", 2)
    for _ in range(3):
        await make_prospect(db_session, await _partner(db_session, ae=ae), prospect_status="ready", do_not_contact=False)
    assert await partner_starts.sweep(db_session, NOW) == 2 and await partner_starts.sweep(db_session, NOW) == 1

    async def boom(*_args):
        raise RuntimeError("broke")

    monkeypatch.setattr(partner_starts, "_sweep", boom)
    assert await partner_starts.sweep(db_session, NOW) == 0 and "campaigns_released" in await tick.run(db_session, NOW, allowed=False)
