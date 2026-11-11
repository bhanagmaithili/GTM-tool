"""A migration batch starting beside others isn't asked for phones that the runs already out will spend (11 Nov: 52 tokens to 1 in eleven minutes)."""
from __future__ import annotations

import uuid

import pytest

from gtm.modules.prospect_runs import batches
from gtm.modules.sourcing.models import StudioJobSlotRecord
from tests.gtm.factories import make_account
from gtm.modules.sourcing.models import StudioRunRecord
from tests.gtm.test_gtm_enrichment_providers import NOW, report

pytestmark = pytest.mark.asyncio


async def sent(session, others: int) -> dict:
    company = await make_account(session)
    slot = await session.get(StudioJobSlotRecord, "prospecting")
    run = batches.queue(session, slot, [(company, "new")], NOW, job="M7")
    session.add_all([StudioRunRecord(id=uuid.uuid4(), job_slot="prospecting", workflow_id="wf", status="running", section="sales", is_test=False, queued_at=NOW, started_at=NOW, counts={}, skipped=[], request={"mode": "batch", "migration_job": "M7"}) for _ in range(others)])
    await session.commit()
    return await batches.build(session, run, NOW)


async def test_phones_are_asked_of_studio_only_while_what_is_above_the_floor_covers_the_runs_already_out(db_session):
    await report(db_session, tokens=40)  # 30 above the floor of 10
    alone = await sent(db_session, 0)
    assert alone["skip_phone_lookup"] is False and alone["accounts"][0]["skip_phone_lookup"] is False
    crowded = await sent(db_session, 7)  # seven others each hold back 5: 35 is more than 30
    assert crowded["skip_phone_lookup"] is True and crowded["accounts"][0]["skip_phone_lookup"] is True


async def test_an_unknown_count_does_not_hold_phones_back(db_session):
    crowded = await sent(db_session, 9)
    assert crowded["skip_phone_lookup"] is False
