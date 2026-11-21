"""S-1.8: the Sales review counts days in the VIEWER's own time zone and no other screen does; the rows are Analytics' own; Other is counted directly; a rep still sees only their own."""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from gtm.modules.analytics import window as analytics_window
from gtm.modules.salesreview import service, windows
from tests.gtm.factories import add_activity, bearer, make_account, make_prospect, make_user, token_for
from tests.gtm.test_analytics_drills import PAGES, _get, _world
from tests.gtm.test_gtm_sales_review import _get as _review

NOW = datetime(2026, 11, 21, 2, 0)  # 07:30 on 21 Nov in India, 18:00 on 20 Nov in Pacific


@pytest.mark.parametrize(("tz", "end"), [("Asia/Kolkata", "2026-11-21"), ("America/Los_Angeles", "2026-11-20"), ("Mars/Base", "2026-11-21"), (None, "2026-11-21")])
async def test_last_7_days_ends_today_in_the_viewers_own_zone(api, db_session, monkeypatch, tz, end):
    monkeypatch.setattr(service, "utc_now_naive", lambda: NOW)
    admin = await make_user(db_session, role="ceo", name="Rakesh")
    body = await _review(api, token_for(admin, "ceo"), "/api/v2/sales-review/weekly", window="last_7_days", **({"tz": tz} if tz else {}))  # an unknown zone falls back to the workspace's (UTC here)
    assert body["window"]["end"] == end and body["window"]["tz"] == (tz if tz and tz != "Mars/Base" else "UTC")
    assert (datetime.fromisoformat(end).date() - datetime.fromisoformat(body["window"]["start"]).date()).days == 6
    assert [kind for kind, _ in body["window"]["options"]] == ["last_7_days", "last_week"]  # the duplicate five-business-days window is gone
    assert any("time zone" in note for note in body["notes"]) and not any("not recorded" in note for note in body["notes"])


async def test_a_remembered_five_business_days_window_falls_back_to_the_default(api, db_session):
    admin = await make_user(db_session, role="ceo", name="Rakesh")
    await service.remember(db_session, admin, "weekly", "last_5_business_days")
    await db_session.commit()
    assert (await _review(api, token_for(admin, "ceo"), "/api/v2/sales-review/weekly"))["window"]["kind"] == windows.DEFAULT_WEEKLY


async def test_the_zone_moves_the_day_boundary_only_where_it_is_asked_for(api, db_session):
    w = await _world(db_session)
    day = (datetime.utcnow() - timedelta(days=5)).date()
    at = datetime.combine(day, datetime.min.time()) + timedelta(hours=20)  # 20:00 UTC: already the next day in India, the same day in Pacific
    account = await make_account(db_session, name="Zone Co", sdr_id=w["sdr_id"])
    person = await make_prospect(db_session, account, sdr_id=w["sdr_id"], email="zone@zone.example")
    await add_activity(db_session, type="call", medium="call", source="manual", created_by_id=w["sdr_id"], created_at=at, contact_id=person, call_outcome="attempted")
    await db_session.commit()
    india = (day + timedelta(days=1)).isoformat()

    def calls(body):
        return next(r["calls"] for r in body["sdrs"] if r["id"] == str(w["sdr_id"]))

    mine = await _get(api, "/api/v2/analytics/activity", w["admin"], from_date=india, to_date=india, tz="Asia/Kolkata")
    assert calls(mine) == 1
    assert calls(await _get(api, "/api/v2/analytics/activity", w["admin"], from_date=india, to_date=india)) == 0  # every other screen: the workspace's zone, unchanged
    assert calls(await _get(api, "/api/v2/analytics/activity", w["admin"], from_date=day.isoformat(), to_date=day.isoformat(), tz="America/Los_Angeles")) == 1
    assert analytics_window.zone_for({"workspace_timezone": "Asia/Tokyo"}, None).key == "Asia/Tokyo" and analytics_window.zone_for({}, "nope/zone").key == "UTC"


async def test_other_is_counted_directly_and_agrees_with_the_split(api, db_session):
    w = await _world(db_session)
    body = await _get(api, "/api/v2/analytics/activity", w["admin"])
    rows = [r for r in [*body["sdrs"], *body["aes"]] if r["responded"]]
    assert rows and all(r["other"] == r["responded"] - r["positive"] - r["negative"] for r in rows) and any(r["other"] > 0 for r in rows)


async def test_a_zone_changes_nothing_about_who_may_open_a_list(api, db_session):
    w = await _world(db_session)
    zone = {"drill_tz": "Asia/Kolkata"}
    for page in ("accounts", "people"):
        key = "team_touched" if page == "accounts" else "team_people_reached"
        assert (await api.get(PAGES[page], params={"drill": key, **zone}, headers=bearer(w["sdr"]))).status_code == 403  # a rep still cannot open the team's lists
    assert (await api.get(PAGES["accounts"], params={"drill": "touched", "drill_user": str(w["ae_id"]), **zone}, headers=bearer(w["sdr"]))).status_code == 403  # nor someone else's
    assert (await api.get(PAGES["accounts"], params={"drill": "touched", **zone}, headers=bearer(w["sdr"]))).status_code == 200  # their own, as before
    assert (await api.get(PAGES["accounts"], params={"drill": "team_touched", **zone}, headers=bearer(w["admin"]))).status_code == 200
    assert (await api.get("/api/v2/analytics/activity/team-rows", params={"kind": "calls", "tz": "Asia/Kolkata"}, headers=bearer(w["sdr"]))).status_code == 403
    assert (await api.get("/api/v2/analytics/mine/activity-rows", params={"kind": "calls", "user_id": str(w["ae_id"]), "tz": "Asia/Kolkata"}, headers=bearer(w["sdr"]))).status_code == 403
