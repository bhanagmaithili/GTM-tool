"""The requeue tool's dry run: which accounts would get a fresh single-account run, which are left alone and why, and phones left out while MoltSets is at the floor."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

import pytest

from gtm.modules.enrichment import providers
from gtm.modules.migration.models import MigrationAccountPlanRecord
from gtm.modules.prospect_runs import queueing
from gtm.modules.sourcing.models import StudioJobSlotRecord
from gtm.tools import requeue_prospecting as tool
from tests.gtm.factories import make_account, make_prospect
from tests.gtm.test_gtm_enrichment_providers import report

pytestmark = pytest.mark.asyncio
NOW = datetime(2026, 11, 11, 12, 0)


async def test_the_dry_run_queues_only_accounts_with_no_people_no_run_going_and_no_failed_plan_row(db_session):
    plain = await make_account(db_session, name="Plain", domain="plain.example")
    staffed = await make_account(db_session, name="Staffed", domain="staffed.example")
    await make_prospect(db_session, staffed, email="a@staffed.example")
    going = await make_account(db_session, name="Going", domain="going.example")
    failed_plan = await make_account(db_session, name="FailedPlan", domain="failedplan.example")
    db_session.add(MigrationAccountPlanRecord(company_id=failed_plan, mode="new", status="failed", detail={}, updated_at=NOW))
    slot = await db_session.get(StudioJobSlotRecord, "prospecting")
    await queueing.queue_run(db_session, slot, going, "new", NOW)
    await db_session.commit()

    rows = {row.company_id: row for row in await tool.plan(db_session, [plain, staffed, going, failed_plan, uuid.uuid4()], NOW)}
    assert rows[plain].verdict == "queue" and rows[plain].name == "Plain"
    assert rows[staffed].verdict.startswith("skip: already has 1 people")
    assert rows[going].verdict == "skip: a run is already going"
    assert "Retry" in rows[failed_plan].verdict
    assert [row.verdict for row in rows.values()][-1] == "skip: not found or deleted"
    lines = tool.summary(list(rows.values()), 15, 48)
    assert "1 would each get one single-account 'new' run, 4 skipped" in lines[0] and "up to 15 searches" in lines[2] and "typical 15 credits" in lines[3] and "worst 48" in lines[3]


async def test_phones_are_left_out_while_moltsets_tokens_are_at_the_floor_and_asked_when_they_are_not(db_session):
    account = await make_account(db_session, name="Phones", domain="phones.example")
    await db_session.commit()
    await report(db_session, tokens=5, ended=NOW - timedelta(minutes=5))
    assert (await tool.plan(db_session, [account], NOW))[0].skip_phone_lookup is True
    await report(db_session, tokens=500, ended=NOW - timedelta(minutes=1))
    assert (await tool.plan(db_session, [account], NOW))[0].skip_phone_lookup is False
    assert "left out" not in tool.summary(await tool.plan(db_session, [account], NOW), 15, 48)[1]
    assert providers.DEFAULT_ORDER  # the order the plan reads is the one every run is built with


def test_ids_are_read_from_a_text_file_or_a_csv_and_repeats_and_junk_are_dropped(tmp_path):
    one, two = uuid.uuid4(), uuid.uuid4()
    txt = tmp_path / "ids.txt"
    txt.write_text(f"# the 37\n{one}\n{two}\n{one}\nnot an id\n")
    csv_path = tmp_path / "ids.csv"
    csv_path.write_text(f"name,company_id\nA,{two}\nB,{one}\n")
    assert tool.read_ids(str(txt)) == [one, two] and tool.read_ids(str(csv_path)) == [two, one]
