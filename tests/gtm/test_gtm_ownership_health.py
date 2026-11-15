"""Ownership health (Rakesh, 15 Nov 2026): accounts with no owner, AE or SDR and deals that differ from their account, worked out at read time; the morning bell stays off until the switch is on."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import text

from gtm.modules.dealcycle import store
from gtm.modules.ownershiphealth import job, query
from tests.gtm.factories import bearer, insert_row, make_account, make_deal, make_user, token_for


async def _partner_row(db, account, *, ae=None, sdr=None, status="active"):
    await db.execute(text("INSERT INTO company_workspace (id, company_id, workspace, ae_id, sdr_id, status, created_at, updated_at) VALUES (:id, :c, 'partner', :ae, :sdr, :status, now(), now())"), {"id": uuid.uuid4(), "c": account, "ae": ae, "sdr": sdr, "status": status})


async def _issues(db):
    found = await query.build(db)
    return {(row.account_name, row.issue, row.side, row.info) for row in found.rows}, found


async def test_each_check_and_what_it_leaves_out(db_session):
    ae, sdr, other = await make_user(db_session, role="ae", name="Ada"), await make_user(db_session, role="sdr", name="Sam"), await make_user(db_session, role="ae", name="Bo")
    await make_account(db_session, name="Fine", domain="fine.example", assigned_to_id=ae, sdr_id=sdr)
    await make_account(db_session, name="Nobody", domain="nobody.example")
    await make_account(db_session, name="NoSdr", domain="nosdr.example", assigned_to_id=ae)
    await make_account(db_session, name="NoAe", domain="noae.example", sdr_id=sdr)
    await make_account(db_session, name="Parked", domain="parked.example", account_status="not_a_fit")
    await make_account(db_session, name="Gone", domain="gone.example", deleted_at=datetime(2026, 11, 1))
    customer = await make_account(db_session, name="Customer", domain="customer.example", assigned_to_id=ae)
    await make_deal(db_session, customer, name="Customer - Beacon", stage="closed_won", assigned_to_id=ae)
    differs = await make_account(db_session, name="Differs", domain="differs.example", assigned_to_id=ae, sdr_id=sdr)
    await make_deal(db_session, differs, name="Differs - Beacon", stage="demo_done", assigned_to_id=other, sdr_id=sdr)
    await make_deal(db_session, differs, name="Differs - Won", stage="closed_won", assigned_to_id=other, sdr_id=sdr)  # closed: history doesn't nag
    await make_deal(db_session, differs, name="[Test] Differs", stage="demo_done", assigned_to_id=other, sdr_id=sdr)
    await db_session.commit()
    found, whole = await _issues(db_session)
    assert found == {("Nobody", "no_owner", "sales", False), ("NoSdr", "no_sdr", "sales", False), ("NoAe", "no_ae", "sales", False), ("Customer", "no_sdr", "sales", True), ("Differs", "deal_owner_differs", "sales", False)}
    # The customer with an AE and no SDR is information only; and the closed and test deals add nothing.
    assert (whole.counts.accounts, whole.counts.deals) == (3, 1)
    assert next(row for row in whole.rows if row.account_name == "NoAe").suggested_fix == ""


async def test_a_partner_account_is_judged_on_its_partner_owners_and_a_sourcing_backlog_account_is_left_out(db_session):
    ae = await make_user(db_session, role="ae", name="Ada")
    anandraj = await make_user(db_session, role="partner", name="Anandraj")
    moved = await make_account(db_session, name="Moved", domain="moved.example")  # no sales owners, partner-only
    await _partner_row(db_session, moved, ae=anandraj)  # partner AE but no partner SDR
    owned = await make_account(db_session, name="OwnedBoth", domain="ownedboth.example")
    await _partner_row(db_session, owned, ae=anandraj, sdr=anandraj)
    waiting = await make_account(db_session, name="Waiting", domain="waiting.example")
    await insert_row(db_session, "sourcing_accounts", section="sales", company_id=waiting, company_name="Waiting", motion="M1", domain="waiting.example", research="{}", status="backlog", is_test=False, created_at=datetime(2026, 11, 1), updated_at=datetime(2026, 11, 1))
    both = await make_account(db_session, name="Both", domain="both.example", assigned_to_id=ae, sdr_id=ae)  # sales side complete
    await _partner_row(db_session, both)  # partner side empty
    await db_session.commit()
    found, _ = await _issues(db_session)
    assert found == {("Moved", "no_sdr", "partner", False), ("Both", "no_owner", "partner", False)}  # Moved never shows as ownerless in Sales; Waiting is still in the backlog


async def test_a_suggestion_only_when_one_person_owns_every_open_deal(db_session):
    ada = await make_user(db_session, role="ae", name="Ada")
    account = await make_account(db_session, name="Globex", domain="globex.example")
    await make_deal(db_session, account, name="Globex - Beacon", stage="demo_done", assigned_to_id=ada)
    await db_session.commit()
    _, whole = await _issues(db_session)
    assert "Ada owns the open deal as AE" in whole.rows[0].suggested_fix


async def test_a_row_is_gone_the_moment_the_owner_is_set(db_session):
    ae, sdr = await make_user(db_session, role="ae"), await make_user(db_session, role="sdr")
    account = await make_account(db_session, name="Later", domain="later.example")
    await db_session.commit()
    assert [row.issue for row in (await query.build(db_session)).rows] == ["no_owner"]
    await db_session.execute(text("UPDATE companies SET assigned_to_id = :ae, sdr_id = :sdr WHERE id = :id"), {"ae": ae, "sdr": sdr, "id": account})
    await db_session.commit()
    assert (await query.build(db_session)).rows == []


async def _head(db, switch):
    john = await make_user(db, role="sales_head", name="John", email="john@example.com")
    settings = await store.settings_of(db)
    settings.john_email, settings.ownership_flag_on = "john@example.com", switch
    await make_account(db, name="Nobody", domain="nobody.example")
    await db.commit()
    return john


async def _bells(db, person):
    return (await db.execute(text("SELECT count(*) FROM notifications WHERE user_id = :u AND dedup_key LIKE 'ownership_health:%'"), {"u": person})).scalar_one()


async def test_the_morning_message_sends_nothing_while_the_switch_is_off(db_session):
    john = await _head(db_session, False)
    assert await job.tick(db_session, datetime(2026, 11, 16, 15, 1)) == 0
    assert await _bells(db_session, john) == 0
    assert (await db_session.execute(text("SELECT count(*) FROM tasks WHERE source = 'ownership_health'"))).scalar_one() == 0


async def test_with_the_switch_on_one_bell_and_one_task_a_day_and_nothing_on_a_clean_day(db_session):
    john = await _head(db_session, True)
    now = datetime(2026, 11, 16, 15, 1)
    assert await job.tick(db_session, now) == 1 and await job.tick(db_session, now) == 0  # the second tick the same day does nothing
    assert await _bells(db_session, john) == 1
    task = (await db_session.execute(text("SELECT title, assigned_to_id, status FROM tasks WHERE source = 'ownership_health'"))).one()
    assert task.assigned_to_id == john and task.status == "open" and task.title.startswith("Ownership health: 1 account needs an owner")
    await db_session.execute(text("UPDATE companies SET assigned_to_id = :j, sdr_id = :j"), {"j": john})
    await db_session.commit()
    assert await job.tick(db_session, datetime(2026, 11, 17, 15, 1)) == 0  # nothing to flag: no new bell, and yesterday's task is closed
    assert (await db_session.execute(text("SELECT count(*) FROM tasks WHERE source = 'ownership_health' AND status = 'open'"))).scalar_one() == 0


async def test_only_admins_open_the_list(api, db_session):
    head, rep = await make_user(db_session, role="sales_head"), await make_user(db_session, role="ae")
    await db_session.commit()
    assert (await api.get("/api/v2/ownership-health", headers=bearer(token_for(rep, "ae")))).status_code == 403
    page = await api.get("/api/v2/ownership-health", headers=bearer(token_for(head, "sales_head")))
    assert page.status_code == 200 and page.json()["switch_on"] is False
