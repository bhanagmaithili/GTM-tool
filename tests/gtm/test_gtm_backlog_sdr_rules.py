"""Account Backlog: an account leaves Unassigned only with an AE and an SDR, and the SDR suggested goes by where the prospects are (Annie, 5 Nov)."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import text

from app.tasks.sourcing import sync_assignments
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.sourcing import backlog
from gtm.modules.sourcing.models import SourcingAccountRecord
from gtm.platform.auth import Actor
from gtm.platform.identity import UserPermissionRecord
from tests.gtm.factories import make_account, make_prospect, make_user

pytestmark = pytest.mark.asyncio

NOW = datetime(2026, 11, 6, 17, 0)
TODAY = NOW.date()
SALES = {"sales", "partner"}


def row(domain: str, *, section: str = "sales", motion: str = "M1", status: str = "approved", **columns: Any) -> SourcingAccountRecord:
    values = {"company_name": domain.split(".")[0].title(), "research": {}, "research_history": [], "routing_notes": [], "review_loop_state": "none", "backlog_at": NOW - timedelta(days=3), **columns}
    return SourcingAccountRecord(section=section, motion=motion, domain=domain, status=status, **values)


def annie_as(user_id) -> Actor:
    return Actor(user_id=user_id, role="sdr", name="Annie", email="annie@beacon.test")


async def listed(session, view: str):
    rows, total = await backlog.list_backlog(session, "sales", view, "company", None, 50, 0, TODAY)
    return {item.company_name: item for item in rows}, total


async def test_an_account_with_an_ae_stays_in_unassigned_until_it_has_an_sdr_too(db_session):
    ae, sdr, annie = await make_user(db_session, role="ae", name="Ada AE"), await make_user(db_session, role="sdr", name="Sam SDR"), await make_user(db_session, role="sdr", name="Annie")
    kept, other = row("acme.com"), row("beta.com", status="backlog")
    db_session.add_all([kept, other])
    await db_session.flush()

    kept_id = kept.id
    await backlog.assign(db_session, annie_as(annie), SALES, [kept_id], ae, NOW)

    # The AE is chosen and shown, and the account is still listed as waiting for its SDR.
    shown, total = await listed(db_session, "unassigned")
    assert total == 2 and (shown["Acme"].assigned_ae.name, shown["Acme"].assigned_sdr, shown["Acme"].suggested_ae) == ("Ada AE", None, None)
    assert shown["Acme"].suggested_sdr is not None  # still to choose
    overview = await backlog.overview(db_session, "sales", TODAY)
    assert (overview.unassigned, overview.assigned) == (2, 0)
    # The AE is written and told at once, without waiting for the SDR.
    company = kept.company_id
    assert await sync_assignments(db_session) == 1
    db_session.expire_all()
    assert (await db_session.get(AccountRecord, company)).assigned_to_id == ae
    assert await db_session.scalar(text("SELECT count(*) FROM notifications WHERE user_id = :u AND type = 'sourcing_assigned'"), {"u": ae}) == 1
    assert await db_session.scalar(text("SELECT count(*) FROM tasks WHERE recommended_action IS NOT NULL AND assigned_to_id = :u"), {"u": ae}) >= 1  # its campaign task

    await backlog.assign_sdr(db_session, SALES, [kept_id], sdr, NOW)

    await db_session.refresh(kept)
    assert kept.status == "assigned"
    overview = await backlog.overview(db_session, "sales", TODAY)
    assert (overview.unassigned, overview.assigned) == (1, 1)
    assert list((await listed(db_session, "assigned"))[0]) == ["Acme"]


async def test_an_sdr_chosen_first_waits_for_the_ae(db_session):
    ae, sdr, annie = await make_user(db_session, role="ae"), await make_user(db_session, role="sdr", name="Sam SDR"), await make_user(db_session, role="sdr", name="Annie")
    first = row("acme.com")
    db_session.add(first)
    await db_session.flush()

    await backlog.assign_sdr(db_session, SALES, [first.id], sdr, NOW)
    assert (first.status, first.assigned_sdr_id) == ("approved", sdr)
    shown, _ = await listed(db_session, "unassigned")
    assert (shown["Acme"].assigned_sdr.name, shown["Acme"].assigned_ae, shown["Acme"].suggested_sdr) == ("Sam SDR", None, None)

    await backlog.assign(db_session, annie_as(annie), SALES, [first.id], ae, NOW)

    assert (first.status, first.assigned_ae_id, first.assigned_sdr_id) == ("assigned", ae, sdr)


async def test_a_snoozed_account_assigned_an_ae_comes_back_to_unassigned_and_a_partner_account_has_no_sdr_to_wait_for(db_session):
    ae, annie = await make_user(db_session, role="ae"), await make_user(db_session, role="sdr", name="Annie")
    db_session.add(UserPermissionRecord(user_id=ae, capability="partner_workspace", allowed=True))
    snoozed = row("acme.com", status="snoozed", snoozed_until=date(2026, 12, 1))
    partner = row("pshop.com", section="partner", motion="M3")
    db_session.add_all([snoozed, partner])
    await db_session.flush()

    await backlog.assign(db_session, annie_as(annie), SALES, [snoozed.id], ae, NOW)
    await backlog.assign(db_session, annie_as(annie), SALES, [partner.id], ae, NOW)

    assert (snoozed.status, snoozed.snoozed_until, snoozed.assigned_ae_id) == ("backlog", None, ae)
    assert (partner.status, partner.assigned_ae_id) == ("assigned", ae)  # partner: as before


async def test_an_account_with_an_ae_leaves_the_needs_an_owner_and_thin_panels_and_cant_be_snoozed_or_dismissed(db_session):
    ae, annie = await make_user(db_session, role="ae"), await make_user(db_session, role="sdr", name="Annie")
    hot, quiet = row("hot.com", high_intent=True), row("quiet.com", high_intent=True)
    db_session.add_all([hot, quiet])
    await db_session.flush()
    assert {item.company_name for item in await backlog.action_items(db_session, "sales", TODAY)} == {"Hot", "Quiet"}

    await backlog.assign(db_session, annie_as(annie), SALES, [hot.id], ae, NOW)

    assert [item.company_name for item in await backlog.action_items(db_session, "sales", TODAY)] == ["Quiet"]
    snoozed = await backlog.snooze(db_session, SALES, [hot.id], date(2026, 12, 1), TODAY, NOW)
    dismissed = await backlog.dismiss(db_session, SALES, [hot.id], "No", NOW)
    note = {"company": "Hot", "reason": "It has an AE: pick its SDR to finish assigning it"}
    assert (snoozed.changed, snoozed.skipped, dismissed.changed, dismissed.skipped) == (0, [note], 0, [note])
