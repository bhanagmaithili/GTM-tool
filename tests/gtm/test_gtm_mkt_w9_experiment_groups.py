"""W9: an experiment's name, two comparison groups and a CRM-record measure; group values read GA4 sessions (M2's asset_metrics) and demo leads by landing page."""
from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

from gtm.modules.intake.models import InboundLeadRecord
from gtm.modules.marketing_assets.metrics_models import AssetMetric
from gtm.modules.marketing_assets.models import AssetRecord
from gtm.modules.marketing_plan import experiment_measures as em
from gtm.modules.marketing_plan.experiments_models import ExperimentRecord
from tests.gtm.test_gtm_marketing_control import _person
from tests.gtm.test_gtm_marketing_control_experiments import BASE, _plan

GROUPS = [{"label": "Comparison", "patterns": ["/compare/", "/vs/"]}, {"label": "Category", "patterns": ["/implementation"]}]


def test_patterns_match_by_plain_text_on_host_and_path_only():
    assert em.matches("https://www.Beacon.li/compare/x?utm=1", ["/compare/"])
    assert not em.matches("https://beacon.li/blog/compare", ["/compare/"])
    assert not em.matches("https://beacon.li/vs/y", [])
    assert not em.matches(None, ["/vs/"])


async def _lead(session, url, *, when=datetime(2026, 11, 20, tzinfo=UTC), form="demo", test=False):
    session.add(InboundLeadRecord(source="api", status="accepted", received_at=when, form=form, is_test=test, attribution={"landing_page_url": url} if url else {}))


async def _need_ga4_source(db_session) -> None:
    """The GA4 weekly sessions rows need M2's migration (the Google sync) to allow source 'ga4' in asset_metrics; without it these tests cannot insert them."""
    import pytest
    from sqlalchemy import text

    allowed = await db_session.scalar(text("select pg_get_constraintdef(oid) from pg_constraint where conname = 'ck_asset_metrics_source'"))
    if "ga4" not in (allowed or ""):
        pytest.skip("needs M2's migration that allows source 'ga4' in asset_metrics (not on this stack)")


async def test_a_group_gets_sessions_and_demo_leads_over_the_dates(db_session):
    await _need_ga4_source(db_session)
    a = AssetRecord(asset_key="a", title="A", kind="comparison page", url="https://beacon.li/compare/x")
    b = AssetRecord(asset_key="b", title="B", kind="page", url="https://beacon.li/implementation-guide")
    db_session.add_all([a, b])
    await db_session.flush()
    db_session.add_all([AssetMetric(asset_id=a.id, week_start=date(2026, 11, 16), source="ga4", metric="sessions", value=Decimal(40)), AssetMetric(asset_id=a.id, week_start=date(2026, 11, 16), source="ga4", metric="key_events", value=Decimal(9)), AssetMetric(asset_id=b.id, week_start=date(2026, 11, 16), source="ga4", metric="sessions", value=Decimal(70))])
    await _lead(db_session, "https://beacon.li/compare/x")
    await _lead(db_session, "https://beacon.li/vs/y")
    await _lead(db_session, "https://beacon.li/compare/x", test=True)  # test leads never count
    await _lead(db_session, "https://beacon.li/compare/x", when=datetime(2026, 10, 1, tzinfo=UTC))  # before the window
    await _lead(db_session, "https://beacon.li/compare/x", form="newsletter")  # not a demo lead
    await _lead(db_session, None)
    await db_session.commit()
    record = ExperimentRecord(motion_id=None, hypothesis="h", starts_on=date(2026, 11, 16), ends_on=date(2026, 11, 30), groups=GROUPS, crm_measure="leads_by_landing_page")
    values = await em.group_values(db_session, record)
    assert [(v["label"], v["sessions"], v["crm"], v["note"]) for v in values] == [("Comparison", 40.0, 2.0, None), ("Category", 70.0, 0.0, None)]


async def test_no_source_is_not_a_zero(db_session):
    record = ExperimentRecord(motion_id=None, hypothesis="h", starts_on=date(2026, 11, 16), ends_on=date(2026, 11, 30), groups=GROUPS, crm_measure="leads_by_landing_page")
    values = await em.group_values(db_session, record)
    assert all(v["sessions"] is None and v["note"] == "No source yet" for v in values)
    assert all(v["crm"] == 0.0 for v in values)  # the CRM reader did count: no leads is a real zero
    undated = await em.group_values(db_session, ExperimentRecord(motion_id=None, hypothesis="h", groups=GROUPS, crm_measure="leads_by_landing_page"))
    assert all(v["sessions"] is None and v["crm"] is None and "start date" in v["note"] for v in undated)
    nopattern = await em.leads_by_landing_page(db_session, [], date(2026, 11, 1), date(2026, 11, 30))
    assert nopattern is None


async def test_the_api_stores_name_groups_and_measure_and_shows_the_values(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    owner, _ = await _person(db_session, "marketing")
    await _plan(db_session, owner)
    made = await api.post(f"{BASE}/motions/be-found/experiments", json={"hypothesis": "h", "name": "Comparison vs category", "groups": GROUPS, "crm_measure": "leads_by_landing_page", "starts_on": "2026-11-16"}, headers=ceo)
    assert made.status_code == 201
    exp = made.json()
    assert exp["name"] == "Comparison vs category" and exp["crm_measure"] == "leads_by_landing_page" and [g["label"] for g in exp["groups"]] == ["Comparison", "Category"]
    assert [g["label"] for g in exp["group_values"]] == ["Comparison", "Category"] and exp["group_values"][0]["sessions"] is None
    url = f"{BASE}/experiments/{exp['id']}"
    assert (await api.patch(url, json={"crm_measure": "nope"}, headers=ceo)).status_code == 422
    assert (await api.patch(url, json={"groups": GROUPS + [GROUPS[0]]}, headers=ceo)).status_code == 422  # two groups at most
    cleared = (await api.patch(url, json={"name": " "}, headers=ceo)).json()
    assert cleared["name"] is None and cleared["hypothesis"] == "h"  # falls back to the old text
    plain = (await api.post(f"{BASE}/motions/be-found/experiments", json={"hypothesis": "old style"}, headers=ceo)).json()
    assert plain["name"] is None and plain["groups"] is None and plain["group_values"] == []
