"""Control panel CP1f: tile editing, typed values with source and as-of, outside-tool metric values, and tiles that read the asset metrics and ads exports."""
from __future__ import annotations

import uuid
from datetime import date, timedelta

from gtm.modules.marketing_ads.models import AdExportRecord
from gtm.modules.marketing_assets.metrics_models import AssetMetric
from gtm.modules.marketing_assets.models import AssetRecord
from gtm.modules.marketing_plan.models import TileRecord
from gtm.platform.types import utc_now_naive
from tests.gtm.test_gtm_marketing_control import _person, _plan

BASE = "/api/v2/marketing/control"
NOW = utc_now_naive()
YESTERDAY = (NOW - timedelta(days=1)).isoformat() + "Z"


async def _setup(db_session):
    ceo, h = await _person(db_session, "ceo")
    await _plan(db_session, ceo)
    return ceo, h


async def test_a_manual_tile_is_edited_and_typed_into_with_a_source_and_an_as_of_date(api, db_session):
    _, h = await _setup(db_session)
    made = await api.post(f"{BASE}/motions/be-found/tiles", json={"label": "Branded searches", "target": "500", "context": "per month"}, headers=h)
    assert made.status_code == 201 and made.json()["source_kind"] == "manual" and made.json()["value"] is None and made.json()["can_enter"] is True
    tid = made.json()["id"]

    assert (await api.put(f"{BASE}/tiles/{tid}/value", json={"value": "120", "source": "  ", "as_of": YESTERDAY}, headers=h)).status_code == 422  # source required
    assert (await api.put(f"{BASE}/tiles/{tid}/value", json={"value": "120", "source": "GA4", "as_of": (NOW + timedelta(days=2)).isoformat() + "Z"}, headers=h)).status_code == 422  # not in the future
    typed = await api.put(f"{BASE}/tiles/{tid}/value", json={"value": "120", "source": "GA4 key events", "as_of": YESTERDAY}, headers=h)
    assert typed.status_code == 200 and typed.json()["value"] == 120 and typed.json()["value_source"] == "GA4 key events" and typed.json()["value_as_of"]

    page = (await api.get(f"{BASE}/motions/be-found", headers=h)).json()
    tile = next(t for t in page["tiles"] if t["id"] == tid)
    assert (tile["value"], tile["source"], tile["target"], tile["progress"]) == (120, "GA4 key events", 500, 0.24)
    assert page["header"]["headline"] is not None

    changed = await api.patch(f"{BASE}/tiles/{tid}", json={"label": "Branded search clicks", "target": None, "window_days": 28}, headers=h)
    assert (changed.json()["label"], changed.json()["target"], changed.json()["window_days"]) == ("Branded search clicks", None, 28)
    texts = [e["text"] for e in (await api.get(f"{BASE}/motions/be-found/log", headers=h)).json()]
    assert any("Added the results tile 'Branded searches'" in t for t in texts) and any("Entered 120" in t and "GA4 key events" in t for t in texts) and any("Changed the results tile" in t for t in texts)
    assert (await api.delete(f"{BASE}/tiles/{tid}", headers=h)).status_code == 204
    assert (await api.patch(f"{BASE}/tiles/{tid}", json={"label": "x"}, headers=h)).status_code == 404


async def test_a_metric_tile_reads_the_latest_outside_tool_number_and_keeps_history(api, db_session):
    _, h = await _setup(db_session)
    tile = (await api.post(f"{BASE}/motions/be-found/tiles", json={"label": "Recotap engaged accounts", "source_kind": "metric", "source_ref": "recotap_engaged"}, headers=h)).json()
    assert (await api.post(f"{BASE}/motions/be-found/tiles", json={"label": "No key", "source_kind": "metric"}, headers=h)).status_code == 422
    for value, days in (("40", 9), ("55", 2), ("47", 5)):
        added = await api.post(f"{BASE}/metrics", json={"metric_key": "Recotap Engaged", "value": value, "source": "Recotap export", "as_of": (NOW - timedelta(days=days)).isoformat() + "Z", "motion_key": "be-found"}, headers=h)
        assert added.status_code == 201
    assert added.json()["metric_key"] == "recotap_engaged"
    tiles = (await api.get(f"{BASE}/motions/be-found/tiles", headers=h)).json()["items"]
    mine = next(t for t in tiles if t["id"] == tile["id"])
    assert (mine["value"], mine["value_source"]) == (55, "Recotap export")  # the latest as-of wins, not the last typed
    typed = await api.put(f"{BASE}/tiles/{tile['id']}/value", json={"value": "60", "source": "Recotap UI", "as_of": YESTERDAY}, headers=h)
    assert typed.json()["value"] == 60
    hist = (await api.get(f"{BASE}/metrics?metric_key=recotap_engaged", headers=h)).json()["items"]
    assert [i["value"] for i in hist] == [60, 55, 47, 40]  # nothing overwritten
    assert hist[0]["entered_by"] is not None


async def test_tiles_read_the_asset_metrics_and_the_ads_exports_instead_of_being_typed(api, db_session):
    _, h = await _setup(db_session)
    today = date.today()
    asset = AssetRecord(asset_key="big-book", title="Big Book", kind="page")
    db_session.add(asset)
    await db_session.flush()
    db_session.add_all([
        AssetMetric(asset_id=asset.id, week_start=today - timedelta(days=7), source="search_console", metric="clicks", value=300),
        AssetMetric(asset_id=asset.id, week_start=today - timedelta(days=14), source="search_console", metric="clicks", value=250),
        AssetMetric(asset_id=asset.id, week_start=today - timedelta(days=90), source="search_console", metric="clicks", value=999),  # outside the window
        AdExportRecord(platform="linkedin", file_name="a.csv", period_from=today - timedelta(days=20), period_to=today - timedelta(days=1), totals={"by_currency": {"USD": {"spend": "1000.50"}}}),
        AdExportRecord(platform="reddit", file_name="b.csv", period_from=today - timedelta(days=20), period_to=today - timedelta(days=1), totals={"by_currency": {"USD": {"spend": "200"}}}),
    ])
    await db_session.commit()
    clicks = (await api.post(f"{BASE}/motions/be-found/tiles", json={"label": "Search clicks", "source_kind": "asset_metric", "source_ref": "clicks", "window_days": 30}, headers=h)).json()
    spend = (await api.post(f"{BASE}/motions/be-found/tiles", json={"label": "Ad spend", "source_kind": "ads_spend", "window_days": 30}, headers=h)).json()
    li = (await api.post(f"{BASE}/motions/be-found/tiles", json={"label": "LinkedIn spend", "source_kind": "ads_spend", "source_ref": "LinkedIn", "window_days": 30}, headers=h)).json()
    assert (clicks["value"], clicks["can_enter"]) == (550, False) and "Asset metrics" in clicks["value_source"]
    assert (spend["value"], spend["value_source"].startswith("Ads exports (USD)")) == (1200.5, True)
    assert li["value"] == 1000.5
    assert (await api.put(f"{BASE}/tiles/{clicks['id']}/value", json={"value": "1", "source": "x", "as_of": YESTERDAY}, headers=h)).status_code == 422  # computed: cannot be typed over
    page = (await api.get(f"{BASE}/motions/be-found", headers=h)).json()
    assert {t["label"]: t["value"] for t in page["tiles"]} == {"Search clicks": 550, "Ad spend": 1200.5, "LinkedIn spend": 1000.5}

    db_session.add(AdExportRecord(platform="linkedin", file_name="c.csv", period_from=today - timedelta(days=9), period_to=today, totals={"by_currency": {"GBP": {"spend": "50"}}}))
    await db_session.commit()
    assert next(t for t in (await api.get(f"{BASE}/motions/be-found/tiles", headers=h)).json()["items"] if t["label"] == "Ad spend")["value"] is None  # several currencies: no total
    stored = await db_session.get(TileRecord, uuid.UUID(spend["id"]))
    assert stored.value is None  # a computed value is never written back onto the tile


async def test_only_marketing_admins_reach_tile_editing_and_metrics(api, db_session):
    ceo, h = await _setup(db_session)
    tile = (await api.post(f"{BASE}/motions/be-found/tiles", json={"label": "T"}, headers=h)).json()
    others = [await _person(db_session, role) for role in ("marketing_head", "marketing", "admin", "ae", "sdr")]
    body = {"value": "1", "source": "s", "as_of": YESTERDAY}
    for _, headers in others:
        got = [
            await api.get(f"{BASE}/motions/be-found/tiles", headers=headers), await api.post(f"{BASE}/motions/be-found/tiles", json={"label": "x"}, headers=headers),
            await api.patch(f"{BASE}/tiles/{tile['id']}", json={"label": "x"}, headers=headers), await api.delete(f"{BASE}/tiles/{tile['id']}", headers=headers),
            await api.put(f"{BASE}/tiles/{tile['id']}/value", json=body, headers=headers), await api.post(f"{BASE}/metrics", json={**body, "metric_key": "k"}, headers=headers),
            await api.get(f"{BASE}/metrics", headers=headers),
        ]
        assert [r.status_code for r in got] == [403] * 7
    _, raghav = await _person(db_session, "marketing_head", grant=True)
    assert (await api.get(f"{BASE}/motions/be-found/tiles", headers=raghav)).status_code == 200
    assert (await api.get(f"{BASE}/metrics")).status_code == 401
    assert ceo
