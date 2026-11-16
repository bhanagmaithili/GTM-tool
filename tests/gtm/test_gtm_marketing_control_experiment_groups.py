"""Experiments with a name, page groups and a CRM measure (A2-3): validation, per-group lead counts by landing page path, and admin-only access."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from gtm.modules.intake.models import InboundLeadRecord
from tests.gtm.test_gtm_marketing_control import _person
from tests.gtm.test_gtm_marketing_control_edit import BASE, _plan


def _lead(url, **kw):
    return InboundLeadRecord(source="api", status="accepted", received_at=kw.pop("at", datetime.now(timezone.utc)), channel="website", raw={}, attribution={"landing_page_url": url} if url else {}, **kw)


async def test_an_experiment_takes_a_name_groups_and_a_measure_and_refuses_bad_ones(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    harika, plain = await _person(db_session, "marketing")
    await _plan(db_session, harika)
    url = f"{BASE}/motions/be-found/experiments"
    groups = [{"label": "Comparison pages", "pattern": "/compare/*"}, {"label": "Category pages", "pattern": "/category/*"}]
    made = (await api.post(url, json={"name": "Comparison vs category pages", "hypothesis": "Comparison pages bring more demos", "groups": groups, "crm_measure": "leads_by_landing_page"}, headers=ceo)).json()
    assert made["name"] == "Comparison vs category pages" and made["groups"] == groups and made["crm_measure"] == "leads_by_landing_page"
    assert made["crm_value"] is None  # no start date: nothing to count between, so the page says No source yet
    assert (await api.post(url, json={"hypothesis": "x", "crm_measure": "nonsense"}, headers=ceo)).status_code == 422
    assert (await api.post(url, json={"hypothesis": "x", "groups": [{"label": "Bad", "pattern": "compare"}]}, headers=ceo)).status_code == 422  # a pattern is a path starting with /
    assert (await api.post(url, json={"hypothesis": "x", "groups": [{"label": f"G{i}", "pattern": "/a"} for i in range(7)]}, headers=ceo)).status_code == 422  # at most six
    assert (await api.post(url, json={"hypothesis": "x", "crm_measure": "tier1_approved"}, headers=ceo)).status_code == 422  # a measure the experiment cannot compute is refused, not saved to show No source yet forever
    patched = (await api.patch(f"{BASE}/experiments/{made['id']}", json={"name": "Renamed", "groups": groups[:1]}, headers=ceo)).json()
    assert patched["name"] == "Renamed" and len(patched["groups"]) == 1
    trail = (await api.get(f"{BASE}/trail", params={"record_id": made["id"]}, headers=ceo)).json()
    assert {t["field"] for t in trail} >= {"name", "groups"}
    for call in (api.get(url, headers=plain), api.post(url, json={"hypothesis": "x"}, headers=plain)):
        assert (await call).status_code == 403


async def test_leads_are_counted_per_group_by_landing_page_path_between_the_experiments_dates(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    harika, _ = await _person(db_session, "marketing")
    await _plan(db_session, harika)
    now = datetime.now(timezone.utc)
    db_session.add_all([
        _lead("https://www.beacon.li/compare/rocketlane"), _lead("https://beacon.li/compare/gainsight/?utm_source=x#top"), _lead("https://www.beacon.li/compare"),  # the last has no trailing path: not /compare/*
        _lead("https://www.beacon.li/category/implementation"), _lead("https://www.beacon.li/pricing"), _lead(None),
        _lead("https://www.beacon.li/compare/old", at=now - timedelta(days=20)),  # before the experiment started
        _lead("https://www.beacon.li/compare/test", is_test=True),  # a test lead is left out of every count
    ])
    await db_session.commit()
    start = (date.today() - timedelta(days=3)).isoformat()
    body = {"name": "Comparison vs category", "hypothesis": "Comparison pages win", "starts_on": start, "crm_measure": "leads_by_landing_page",
            "groups": [{"label": "Comparison pages", "pattern": "/compare/*"}, {"label": "Category pages", "pattern": "/category/*"}]}
    made = (await api.post(f"{BASE}/motions/be-found/experiments", json=body, headers=ceo)).json()
    assert made["crm_value"] == [{"label": "Comparison pages", "leads": 2}, {"label": "Category pages", "leads": 1}]
    listed = (await api.get(f"{BASE}/motions/be-found/experiments", headers=ceo)).json()
    assert listed[0]["crm_value"] == made["crm_value"]
    ended = (await api.patch(f"{BASE}/experiments/{made['id']}", json={"ends_on": (date.today() - timedelta(days=2)).isoformat()}, headers=ceo)).json()
    assert ended["crm_value"] == [{"label": "Comparison pages", "leads": 0}, {"label": "Category pages", "leads": 0}]  # the leads came after it ended
