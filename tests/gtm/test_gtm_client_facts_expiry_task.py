"""D38-2: a task 30 days before an approved fact ends; off unless the Marketing settings blob switches it on. Dates are all relative to today."""
from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import select

from gtm.modules.client_facts import expiry_reminder as reminder
from gtm.modules.client_facts.models import ClientFactRecord as Fact
from gtm.modules.client_facts import service
from gtm.modules.sourcing.settings import load as load_settings
from gtm.modules.tasks.repo import tasks
from gtm.platform import workspace
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import make_account, make_user


async def _switch(db_session, on: bool):
    settings = await load_settings(db_session)
    settings.event_sweeps = {**(settings.event_sweeps or {}), reminder.KEY: {"on": on}}
    await db_session.commit()


async def _fact(db_session, account, *, days, status="approved", claim="Cut setup to 4 weeks"):
    now = utc_now_naive()
    fact = Fact(id=uuid.uuid4(), account_id=account, kind="outcome", named=False, claim=claim, value="4 weeks", source_url="https://mail.example/t/1", status=status, expires_on=now.date() + timedelta(days=days), created_at=now, updated_at=now)
    db_session.add(fact)
    await db_session.commit()
    return fact


async def _rows(db_session):
    return (await db_session.execute(select(tasks.c.assigned_to_id, tasks.c.workspace, tasks.c.entity_id, tasks.c.action_payload, tasks.c.system_key).where(tasks.c.source == reminder.TASK_SOURCE))).all()


async def test_the_switch_is_off_by_default_and_then_nothing_is_made(db_session):
    owner = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Encore Co", assigned_to_id=owner)
    await _fact(db_session, account, days=10)
    assert await reminder.sweep(db_session, utc_now_naive()) == 0
    await db_session.commit()
    assert await _rows(db_session) == []


async def test_one_task_for_the_account_owner_once_per_fact_and_end_date(db_session):
    owner = await make_user(db_session, role="ae")
    account = await make_account(db_session, name="Encore Co", assigned_to_id=owner)
    soon, later = await _fact(db_session, account, days=10), await _fact(db_session, account, days=90, claim="far away")
    await _switch(db_session, True)
    now = utc_now_naive()
    assert await reminder.sweep(db_session, now) == 1
    assert await reminder.sweep(db_session, now + timedelta(days=1)) == 0
    await db_session.commit()
    (row,) = await _rows(db_session)
    assert row.assigned_to_id == owner and row.workspace == workspace.SALES and row.entity_id == account and row.system_key == reminder.task_key(soon)
    assert later.id != soon.id
    soon.expires_on = soon.expires_on + timedelta(days=5)  # a changed end date earns its own task
    await db_session.commit()
    assert await reminder.sweep(db_session, now) == 1


async def test_only_approved_unexpired_facts_inside_the_window_are_asked_about(db_session):
    account = await make_account(db_session, name="Encore Co")
    await _fact(db_session, account, days=10, status="draft", claim="draft")
    await _fact(db_session, account, days=-3, claim="already over")
    await _switch(db_session, True)
    assert await reminder.sweep(db_session, utc_now_naive()) == 0


async def test_with_no_owner_the_task_waits_unassigned_for_a_person(db_session):
    account = await make_account(db_session, name="Encore Co")
    await _fact(db_session, account, days=10)
    await _switch(db_session, True)
    assert await reminder.sweep(db_session, utc_now_naive()) == 1
    await db_session.commit()
    (row,) = await _rows(db_session)
    assert row.assigned_to_id is None and row.workspace == workspace.MARKETING and row.action_payload["owner_role"] == "to_assign"


async def test_an_expired_fact_is_left_out_of_what_is_usable(db_session):
    account = await make_account(db_session, name="Encore Co")
    live, over = await _fact(db_session, account, days=10), await _fact(db_session, account, days=-1, claim="over")
    assert service.usable(live) is True and service.usable(over) is False
