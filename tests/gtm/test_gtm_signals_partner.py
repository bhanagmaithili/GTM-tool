"""A Sales Navigator signal on an account only Partnerships works goes to its partner AE, in Partnerships' My day, not Unmatched
(Rakesh, 5 Nov: Hitachi Vantara's signal should go to Partnerships)."""
from __future__ import annotations

import uuid
from typing import Any

import pytest
from sqlalchemy import select, text, update

from gtm.modules.intent.models import IntentSignalRecord
from gtm.modules.linkedin_watch.models import EngageItemRecord
from gtm.modules.watchtower import config, signals, triage
from gtm.modules.watchtower.schemas import IncomingSignal, SignalsBody
from gtm.platform import workspace
from gtm.platform.config import get_settings
from gtm.platform.types import utc_now_naive
from gtm.tools import rematch_unmatched_signals as rematch
from tests.gtm.factories import bearer, make_account, make_user, token_for

pytestmark = pytest.mark.asyncio

NOW = utc_now_naive()


def alert(**fields: Any) -> IncomingSignal:
    return IncomingSignal(**{"type": "job_change", "key": "h1", "person": "Mia Chen", "person_url": "https://www.linkedin.com/in/mia-chen", "company": "Hitachi Vantara", "detail": "Now VP Services", "captured_at": NOW.isoformat(), **fields})


async def sent(session, *items: IncomingSignal):
    rep = await make_user(session, role="ae", name="Zoe Capture")
    await config.config_for(session, rep, None, NOW, seen=True)
    return await signals.take_in(session, rep, SignalsBody(run_id="run-1", signals=list(items)), "watchtower/0.3.0", NOW)


async def partner_account(session, **owners: Any) -> tuple[uuid.UUID, uuid.UUID]:
    """Hitachi Vantara, with Anandraj as its partner AE."""
    anandraj = await make_user(session, role="ae", name="Anandraj")
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'partner_workspace', true)"), {"id": anandraj})
    account = await make_account(session, name="Hitachi Vantara", domain="hitachivantara.com", **owners)
    await session.execute(
        text("INSERT INTO company_workspace (id, company_id, workspace, ae_id, created_at, updated_at) VALUES (:id, :c, 'partner', :ae, now(), now())"),
        {"id": uuid.uuid4(), "c": account, "ae": anandraj},
    )
    return account, anandraj


async def signal_tasks(session, account) -> list:
    return list((await session.execute(text("SELECT title, assigned_to_id, workspace FROM tasks WHERE entity_id = :id AND system_key LIKE 'signal:%'"), {"id": account})).all())


async def test_a_signal_on_an_account_only_partnerships_works_goes_to_the_partner_ae_in_partner_my_day(api, db_session):
    assert not get_settings().enable_system_tasks  # production's setting: the partner task is one "for a person", so it lists anyway
    account, anandraj = await partner_account(db_session)

    result = await sent(db_session, alert())

    row = await db_session.scalar(select(IntentSignalRecord))
    assert result.unmatched == 0 and (row.triage, row.company_id) == (None, account)
    [task] = await signal_tasks(db_session, account)
    assert tuple(task) == ("Mia Chen at Hitachi Vantara started a new role. Reach out while it's fresh.", anandraj, "partner")
    assert await db_session.scalar(select(EngageItemRecord.user_id)) == anandraj  # and since 13 Nov its Engage on LinkedIn item too, on the partner My day
    headers = bearer(token_for(anandraj, "ae"))
    partner = (await api.get("/api/v2/my-day", headers={**headers, workspace.HEADER: "partner"})).json()
    sales = (await api.get("/api/v2/my-day", headers=headers)).json()
    assert [item["title"] for item in partner["tasks"]] == [task.title] and sales["tasks"] == []
    [shown] = (await triage.listed(db_session, "sent", 50, 0, NOW)).items
    assert shown.ae.name == "Anandraj"


async def test_sales_owners_win_and_a_sales_sdr_still_waits_for_annie(db_session):
    sales_ae = await make_user(db_session, role="ae", name="Bhavya")
    owned, _ = await partner_account(db_session, assigned_to_id=sales_ae)
    await sent(db_session, alert())
    [task] = await signal_tasks(db_session, owned)
    assert (task.assigned_to_id, task.workspace) == (sales_ae, "sales")

    await db_session.execute(text("DELETE FROM intent_signal"))
    await db_session.execute(text("UPDATE companies SET assigned_to_id = NULL, sdr_id = :sdr WHERE id = :id"), {"sdr": await make_user(db_session, role="sdr"), "id": owned})
    await sent(db_session, alert(key="h2"))
    assert (await db_session.scalar(select(IntentSignalRecord))).triage == "unmatched"


async def test_a_partner_ae_who_has_left_gets_nothing_and_it_waits(db_session):
    account, anandraj = await partner_account(db_session)
    await db_session.execute(text("UPDATE users SET is_active = false WHERE id = :id"), {"id": anandraj})
    await sent(db_session, alert())
    assert (await db_session.scalar(select(IntentSignalRecord))).triage == "unmatched" and await signal_tasks(db_session, account) == []


async def test_the_rematch_tool_sends_waiting_ones_to_the_partner_ae_only_when_applied(db_session):
    account, anandraj = await partner_account(db_session)
    await sent(db_session, alert())
    # It came in before the rule.
    await db_session.execute(update(IntentSignalRecord).values(triage="unmatched", company_id=None, domain=None))
    await db_session.execute(text("DELETE FROM tasks"))
    await db_session.commit()
    [row] = (await triage.listed(db_session, "unmatched", 50, 0, NOW)).items
    assert (row.owner_state, row.ae.name) == ("partner_ae", "Anandraj")

    _, lines = await rematch.run(db_session, apply_it=False)
    assert "  to partner owner: 1" in lines and "    Anandraj: Hitachi Vantara, 1 signal" in lines
    assert (await db_session.scalar(select(IntentSignalRecord))).triage == "unmatched"

    await rematch.run(db_session, apply_it=True)
    row = await db_session.scalar(select(IntentSignalRecord).execution_options(populate_existing=True))
    assert (row.triage, row.company_id) == (None, account)
    [task] = await signal_tasks(db_session, account)
    assert (task.assigned_to_id, task.workspace) == (anandraj, "partner")
