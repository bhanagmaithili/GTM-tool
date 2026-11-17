"""W8: the 'Comparison vs category pages' experiment loader. Dry run writes nothing; apply creates one row once; an existing one is never touched."""
from __future__ import annotations

import csv
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select

from gtm.modules.marketing_plan import experiment_loader as loader
from gtm.modules.marketing_plan.experiments_models import ExperimentRecord
from gtm.modules.marketing_assets.metrics_models import AssetMetric
from gtm.modules.marketing_assets.models import AssetRecord
from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord
from gtm.tools import load_comparison_experiment as tool


async def _plan(session):
    motion = MotionRecord(key="be-found", letter="A", name="Be found", lead_user_ids=[], sort_order=1, program_value="be-found")
    session.add(motion)
    await session.flush()
    session.add(ChannelRecord(motion_id=motion.id, name=loader.CHANNEL_NAME, state="experiment"))
    await session.commit()
    return motion


async def _count(session):
    return await session.scalar(select(func.count()).select_from(ExperimentRecord))


async def test_dry_run_reports_create_and_gaps_and_writes_nothing(db_session):
    await _plan(db_session)
    result = await loader.apply(db_session, dry_run=True)
    assert result["action"] == "create" and result["channel"] == loader.CHANNEL_NAME
    assert "No source yet" in result["metric"] and len(result["metric"]) <= 300
    assert len(result["gaps"]) == 2 and result["crm_measure"] == loader.CRM_MEASURE and len(result["groups"]) == 2
    assert await _count(db_session) == 0


async def test_apply_creates_one_row_once_and_skips_the_second_time(db_session):
    await _plan(db_session)
    first = await loader.apply(db_session, dry_run=False)
    await db_session.commit()
    assert first["action"] == "create" and await _count(db_session) == 1
    row = await db_session.scalar(select(ExperimentRecord))
    assert row.name == loader.NAME and row.crm_measure == loader.CRM_MEASURE and [g["label"] for g in row.groups] == ["Comparison pages", "Category pages"] and row.decision is None
    second = await loader.apply(db_session, dry_run=False)
    assert second["action"] == "skip-existing" and await _count(db_session) == 1


async def test_an_existing_experiment_is_left_exactly_as_it_is(db_session):
    motion = await _plan(db_session)
    db_session.add(ExperimentRecord(motion_id=motion.id, hypothesis="Comparison vs category pages: my own wording", metric="Demo leads"))
    await db_session.commit()
    result = await loader.apply(db_session, dry_run=False)
    await db_session.commit()
    row = await db_session.scalar(select(ExperimentRecord))
    assert result["action"] == "skip-existing" and row.hypothesis.endswith("my own wording") and row.metric == "Demo leads" and await _count(db_session) == 1


async def _need_ga4_source(db_session) -> None:
    """The GA4 weekly sessions rows need M2's migration (the Google sync) to allow source 'ga4' in asset_metrics; without it these tests cannot insert them."""
    import pytest
    from sqlalchemy import text

    allowed = await db_session.scalar(text("select pg_get_constraintdef(oid) from pg_constraint where conname = 'ck_asset_metrics_source'"))
    if "ga4" not in (allowed or ""):
        pytest.skip("needs M2's migration that allows source 'ga4' in asset_metrics (not on this stack)")


async def test_a_registered_sessions_key_drops_the_no_source_gap(db_session):
    await _need_ga4_source(db_session)
    await _plan(db_session)
    asset = AssetRecord(asset_key="cmp-1", title="Beacon vs X", kind="comparison page", url="https://beacon.li/compare/x")
    db_session.add(asset)
    await db_session.flush()
    db_session.add(AssetMetric(asset_id=asset.id, week_start=date(2026, 11, 9), source="ga4", metric="sessions", value=Decimal(10)))
    await db_session.commit()
    result = await loader.apply(db_session, dry_run=True)
    assert "No source yet" not in result["metric"] and len(result["gaps"]) == 1


async def test_without_the_motion_it_refuses(db_session):
    assert (await loader.apply(db_session, dry_run=False))["action"] == "refuse"
    assert await _count(db_session) == 0


def test_the_cli_refuses_apply_without_the_confirm_flag(tmp_path, capsys):
    import argparse
    import asyncio

    args = argparse.Namespace(apply=True, confirm_write_experiment=False, by_word_of="", journal="", out=str(tmp_path / "r.csv"))
    assert asyncio.run(tool.main(args)) == 2
    assert not (tmp_path / "r.csv").exists()


def test_the_report_has_one_experiment_row_and_one_row_per_gap(tmp_path):
    result = {"name": loader.NAME, "action": "create", "reason": "", "metric": "m", "channel": None, "gaps": ["g1", "g2"]}
    path = tmp_path / "r.csv"
    tool.write_report(result, str(path), applied=False)
    rows = list(csv.reader(path.open()))
    assert [r[0] for r in rows[1:]] == ["experiment", "gap", "gap"] and rows[1][2] == "would create"
