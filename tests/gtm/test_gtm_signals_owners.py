"""Annie assigns from the Signals tab with a suggested AE and SDR and nudges what she assigned; Assign SDR in the Account Backlog (P0, 4 Nov)."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import func, select, text

from gtm.modules.intent.models import IntentSignalRecord
from gtm.modules.linkedin_watch.models import EngageItemRecord
from gtm.modules.sourcing import backlog
from gtm.modules.sourcing.models import SourcingAccountRecord
from gtm.modules.watchtower import config, signals, triage
from gtm.modules.watchtower.schemas import IncomingSignal, SignalsBody
from gtm.platform.errors import Unprocessable
from gtm.platform.identity import UserPermissionRecord
from tests.gtm.factories import bearer, make_account, make_prospect, make_user, token_for

pytestmark = pytest.mark.asyncio

NOW = datetime(2026, 11, 4, 12, 0)


@pytest.fixture(autouse=True)
def the_tools_clock(monkeypatch):
    """The tools and the tick under test read the real clock for "in the last 7 days"; these tests' signals were captured at NOW, so the clock they read is NOW."""
    monkeypatch.setattr("gtm.platform.types.utc_now_naive", lambda: NOW)


def alert(**fields: Any) -> IncomingSignal:
    return IncomingSignal(**{"type": "post", "key": "a1", "person": "Jane Doe", "person_url": "https://www.linkedin.com/in/jane-doe", "company": "Acme", "detail": "Our go-live backlog", "captured_at": "2026-11-04T10:00:00Z", **fields})


async def sent(session, *items: IncomingSignal):
    rep = await make_user(session, role="ae", name="Zoe Capture")  # last by name, so never the suggested AE
    await config.config_for(session, rep, None, NOW, seen=True)
    return await signals.take_in(session, rep, SignalsBody(run_id="run-1", signals=list(items)), "watchtower/0.2.0", NOW)


async def one(session) -> IntentSignalRecord:
    return await session.scalar(select(IntentSignalRecord).order_by(IntentSignalRecord.signal_key).execution_options(populate_existing=True))


async def items_for(session, user) -> int:
    return int(await session.scalar(select(func.count()).select_from(EngageItemRecord).where(EngageItemRecord.user_id == user)) or 0)


async def bells(session, user) -> int:
    return int(await session.scalar(text("SELECT count(*) FROM notifications WHERE user_id = :u AND type = 'signal_nudge'"), {"u": user}) or 0)


async def test_a_waiting_signal_suggests_an_ae_and_the_sdr_that_ae_works_with(db_session):
    ae, sdr = await make_user(db_session, role="ae", name="Pravalika"), await make_user(db_session, role="sdr", name="Sandeep")
    await make_account(db_session, name="Paired", domain="paired.com", assigned_to_id=ae, sdr_id=sdr)

    await sent(db_session, alert(company="Stranger"))

    [row] = (await triage.listed(db_session, "unmatched", 50, 0, NOW)).items
    assert (row.suggested_ae.name, row.suggested_sdr.name, row.ae, row.sdr) == ("Pravalika", "Sandeep", None, None)


async def test_assign_writes_the_owners_through_the_tick_then_sends_the_signal_and_annie_can_nudge(db_session):
    from app.tasks.sourcing import sync_signal_assignments

    ae, sdr = await make_user(db_session, role="ae", name="Pravalika"), await make_user(db_session, role="sdr", name="Sandeep")
    await sent(db_session, alert(), alert(key="a2", person="Raj", person_url="https://www.linkedin.com/in/raj"))
    account = await make_account(db_session, name="Acme", domain="acme.com")
    await make_prospect(db_session, account, title="VP Services")
    first = await one(db_session)

    moved = await triage.assign(db_session, first.id, ae, sdr, "Annie", NOW)

    assert moved.moved == 2 and moved.account_id == account and (await triage.listed(db_session, "unmatched", 50, 0, NOW)).total == 0
    assigned = await triage.listed(db_session, "sent", 50, 0, NOW)
    assert assigned.sent == 2 and (assigned.items[0].ae.name, assigned.items[0].sdr.name) == ("Pravalika", "Sandeep")  # who Annie picked, before the tick
    assert await db_session.scalar(text("SELECT assigned_to_id FROM companies WHERE id = :id"), {"id": account}) is None

    assert await sync_signal_assignments(db_session) == 2
    owners = (await db_session.execute(text("SELECT assigned_to_id, sdr_id FROM companies WHERE id = :id"), {"id": account})).one()
    assert tuple(owners) == (ae, sdr)
    assert tuple((await db_session.execute(text("SELECT assigned_to_id, sdr_id FROM contacts WHERE company_id = :id"), {"id": account})).one()) == (ae, sdr)  # prospects follow
    assert await db_session.scalar(text("SELECT count(*) FROM notifications WHERE user_id = :u AND type = 'sourcing_assigned'"), {"u": ae}) == 1
    assert await items_for(db_session, ae) == 2 and await items_for(db_session, sdr) == 2
    assert await sync_signal_assignments(db_session) == 0  # done once

    assert (await triage.nudge(db_session, first.id, "Annie", NOW)).told == 2
    assert (await triage.nudge(db_session, first.id, "Annie", NOW)).told == 0  # once a day each
    assert await bells(db_session, ae) == 1 and await bells(db_session, sdr) == 1
    assert (await triage.listed(db_session, "sent", 50, 0, NOW + timedelta(days=8))).sent == 0  # a week on the list


async def test_assign_is_for_whoever_has_the_signals_tab_not_an_admin_role(api, db_session):
    ae, sdr = await make_user(db_session, role="ae"), await make_user(db_session, role="sdr")
    head, rep, granted = await make_user(db_session, role="sales_head"), await make_user(db_session, role="ae"), await make_user(db_session, role="sdr")
    db_session.add(UserPermissionRecord(user_id=granted, capability="review_sales_sourcing", allowed=True))
    await sent(db_session, alert(), alert(key="a2", company="Beta", person_url="https://www.linkedin.com/in/b"))
    await make_account(db_session, name="Acme", domain="acme.com")
    await make_account(db_session, name="Beta", domain="beta.com")
    await db_session.commit()
    rows = {row.company_name: row.id for row in (await triage.listed(db_session, "unmatched", 50, 0, NOW)).items}
    body = {"ae_id": str(ae), "sdr_id": str(sdr)}

    refused = await api.post(f"/api/v2/watchtower/triage/{rows['Acme']}/assign", json=body, headers=bearer(token_for(rep, role="ae")))
    assert refused.status_code == 403
    by_head = await api.post(f"/api/v2/watchtower/triage/{rows['Acme']}/assign", json=body, headers=bearer(token_for(head, role="sales_head")))
    assert by_head.status_code == 200 and by_head.json()["moved"] == 1
    an_sdr_as_ae = await api.post(f"/api/v2/watchtower/triage/{rows['Beta']}/assign", json={"ae_id": str(sdr)}, headers=bearer(token_for(head, role="sales_head")))
    assert an_sdr_as_ae.status_code == 422
    by_granted = await api.post(f"/api/v2/watchtower/triage/{rows['Beta']}/assign", json=body, headers=bearer(token_for(granted, role="sdr")))
    assert by_granted.status_code == 200
    again = await api.post(f"/api/v2/watchtower/triage/{rows['Beta']}/assign", json=body, headers=bearer(token_for(head, role="sales_head")))
    assert again.status_code == 404  # off the list already


async def test_add_as_account_still_takes_a_candidate_off_the_list_without_assigning_it(db_session):
    from gtm.modules.watchtower import signado

    await signado.take_in(db_session, {"id": "L1", "name": "Jane Doe", "linkedin_url": "https://linkedin.com/in/j", "company": "NewCo", "domain": "newco.io", "engagement_type": "comment", "source": "Rocketlane"}, NOW)
    await make_account(db_session, name="NewCo", domain="newco.io")
    row = await one(db_session)
    assert row.triage == "candidate"

    await triage.attach(db_session, row.id)

    assert (await one(db_session)).triage is None and (await triage.listed(db_session, "sent", 50, 0, NOW)).sent == 0


async def test_backlog_assign_sdr_is_written_to_the_account_once_there_is_one(db_session):
    reviewer, sdr = await make_user(db_session, role="admin"), await make_user(db_session, role="sdr")
    account = await make_account(db_session, name="Backco", domain="backco.example")
    row = SourcingAccountRecord(
        section="sales", motion="M1", domain="backco.example", company_name="Backco", status="approved", reviewed_by_id=reviewer, company_id=account,
        research={}, research_history=[], routing_notes=[], review_loop_state="none", backlog_at=NOW - timedelta(days=1),
    )  # fmt: skip
    db_session.add(row)
    await db_session.flush()

    outcome = await backlog.assign_sdr(db_session, {"sales"}, [row.id], sdr, NOW)

    assert outcome.changed == 1
    refreshed = await db_session.get(SourcingAccountRecord, row.id, populate_existing=True)
    assert (refreshed.assigned_sdr_id, refreshed.status, refreshed.assigned_ae_id) == (sdr, "approved", None)  # the AE and status are untouched
    assert [pending.id for pending in await backlog.pending_sdr_assignments(db_session)] == [row.id]
    [listed], _ = await backlog.list_backlog(db_session, "sales", "unassigned", "rank", None, 50, 0, NOW.date())
    assert listed.assigned_sdr.id == sdr

    from app.tasks.sourcing import sync_sdr_assignments

    assert await sync_sdr_assignments(db_session) == 1
    assert await db_session.scalar(text("SELECT sdr_id FROM companies WHERE id = :id"), {"id": account}) == sdr
    assert await db_session.scalar(text("SELECT count(*) FROM notifications WHERE user_id = :u AND type = 'sourcing_assigned'"), {"u": sdr}) == 1
    assert await backlog.pending_sdr_assignments(db_session) == []

    gone = await make_user(db_session, role="sdr", is_active=False)
    with pytest.raises(Unprocessable):
        await backlog.assign_sdr(db_session, {"sales"}, [row.id], gone, NOW)
