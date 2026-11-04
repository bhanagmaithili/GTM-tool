"""A deleted account's domain gets a new account beside it, and the deleted one stays deleted (production, 4 Nov: the sourcing tick died on appzen.com; migration 275)."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta

import pytest
from sqlalchemy import func, select

from gtm.modules.accounts import held_domains, service as accounts_service
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.prospect_runs import planning
from gtm.modules.prospect_runs.vocabulary import SLOT
from gtm.modules.sourcing.models import SourcingAccountRecord, StudioJobSlotRecord
from gtm.platform.auth import Actor
from tests.gtm.factories import make_account, make_user

pytestmark = pytest.mark.asyncio

NOW = datetime(2026, 11, 4, 17, 0)


def backlog_row(domain: str, reviewer: uuid.UUID) -> SourcingAccountRecord:
    return SourcingAccountRecord(
        section="sales", motion="M1", domain=domain, company_name=domain.split(".")[0].title(), status="approved", reviewed_by_id=reviewer,
        research={"why": "found by research"}, research_history=[], routing_notes=[], review_loop_state="none", backlog_at=NOW - timedelta(days=1),
    )  # fmt: skip


async def system(session) -> Actor:
    user = await make_user(session, role="sdr", name="Annie")
    return Actor(user_id=user, email="annie@beacon.test", name="Annie", role="system")


async def set_slot(session) -> None:
    slot = await session.get(StudioJobSlotRecord, SLOT) or StudioJobSlotRecord(key=SLOT, kind="workflow", schedule="")
    slot.enabled, slot.webhook_sealed = True, "sealed"
    session.add(slot)
    await session.flush()


async def test_a_deleted_accounts_domain_gets_a_new_account_and_the_deleted_one_stays_deleted(db_session):
    deleted = await make_account(db_session, name="AppZen", domain="appzen.example", deleted_at=NOW - timedelta(days=30))
    actor = await system(db_session)
    await set_slot(db_session)
    gone, fresh = backlog_row("appzen.example", actor.user_id), backlog_row("newco.example", actor.user_id)
    db_session.add_all([gone, fresh])
    await db_session.flush()

    queued = await planning.plan_backlogged(db_session, NOW, allowed=True)

    assert gone.company_id is not None and gone.company_id != deleted
    assert (await db_session.get(AccountRecord, deleted, populate_existing=True)).deleted_at is not None
    assert fresh.company_id is not None and queued == 2
    assert await db_session.scalar(select(func.count()).select_from(AccountRecord).where(func.lower(AccountRecord.domain) == "appzen.example")) == 2


async def test_two_live_accounts_still_cant_share_a_domain(db_session):
    once = await make_account(db_session, name="Once", domain="once.example")
    await db_session.commit()
    batch = (await db_session.get(AccountRecord, once)).sourcing_batch_id
    clash = AccountRecord(id=uuid.uuid4(), name="Twice", domain="ONCE.example", sourcing_batch_id=batch, events=[], use_case=[], created_at=NOW, updated_at=NOW)

    assert await held_domains.inserted(db_session, clash) is False


async def test_a_live_accounts_domain_is_reused(db_session):
    live = await make_account(db_session, name="Livco", domain="livco.example")
    actor = await system(db_session)
    row = backlog_row("LivCo.example", actor.user_id)
    db_session.add(row)
    await db_session.flush()

    await planning.apply_companies(db_session, actor, [row])

    assert row.company_id == live


async def test_one_account_for_a_domain_written_twice_in_different_case(db_session):
    actor = await system(db_session)
    rows = [backlog_row("Dupe-Co.example", actor.user_id), backlog_row("dupe-co.example", actor.user_id)]
    db_session.add_all(rows)
    await db_session.flush()

    await planning.apply_companies(db_session, actor, rows)

    assert rows[0].company_id is not None and rows[0].company_id == rows[1].company_id
    assert (await db_session.get(AccountRecord, rows[0].company_id)).domain == "dupe-co.example"


async def test_a_merged_away_domain_goes_to_the_winner_and_the_loser_stays_merged(db_session):
    winner = await make_account(db_session, name="Winner", domain="winner.example", additional_domains=json.dumps(["loser.example"]))
    loser = await make_account(db_session, name="Loser", domain="loser.example", deleted_at=NOW, merged_into_id=winner)
    actor = await system(db_session)
    row = backlog_row("loser.example", actor.user_id)
    db_session.add(row)
    await db_session.flush()

    await planning.apply_companies(db_session, actor, [row])

    assert row.company_id == winner
    assert (await db_session.get(AccountRecord, loser, populate_existing=True)).deleted_at is not None


async def test_when_another_run_took_the_domain_first_this_one_skips_and_the_session_goes_on(db_session):
    taken = await make_account(db_session, name="Raced", domain="raced.example")
    await db_session.commit()
    batch = (await db_session.get(AccountRecord, taken)).sourcing_batch_id
    clash = AccountRecord(id=uuid.uuid4(), name="Raced", domain="raced.example", sourcing_batch_id=batch, events=[], use_case=[], created_at=NOW, updated_at=NOW)

    assert await held_domains.inserted(db_session, clash) is False
    assert await accounts_service.existing_by_domain(db_session, ["raced.example"]) == {"raced.example": taken}
