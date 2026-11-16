"""Control panel metric store CSV import (Ask 6): a dry run first, bad rows listed, duplicates skipped, marketing admins only."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select

from gtm.modules.marketing_plan.metric_models import MetricValueRecord
from gtm.platform.types import utc_now_naive
from tests.gtm.test_gtm_marketing_control import _person, _plan

BASE = "/api/v2/marketing/control"
DAY = (utc_now_naive() - timedelta(days=2)).strftime("%Y-%m-%d")
FUTURE = (utc_now_naive() + timedelta(days=5)).strftime("%Y-%m-%d")
CSV = (
    "Source,Key,Value,As of,Unit,Motion,Note\n"
    f"GA4 key events,Branded Searches,120,{DAY},count,be-found,week 46\n"
    f"Recotap,engaged_accounts,\"1,250\",{DAY},,,\n"
    f"Brevo,newsletter ctr,2.5%,{DAY},percent,,\n"
    f",no_source,5,{DAY},,,\n"
    f"GA4,bad_number,abc,{DAY},,,\n"
    f"GA4,future,5,{FUTURE},,,\n"
    f"GA4,wrong_motion,5,{DAY},,no-such-motion,\n"
)


async def _count(db_session):
    return await db_session.scalar(select(func.count()).select_from(MetricValueRecord))


async def test_dry_run_stores_nothing_then_the_import_stores_good_rows_and_skips_repeats(api, db_session):
    ceo, h = await _person(db_session, "ceo")
    await _plan(db_session, ceo)
    files = {"file": ("m.csv", CSV, "text/csv")}
    dry = await api.post(f"{BASE}/metrics/import", files=files, headers=h)
    assert dry.status_code == 201
    out = dry.json()
    assert (out["dry_run"], out["rows_total"], out["added"], out["duplicates"], out["bad"]) == (True, 7, 3, 0, 4)
    assert [(r["line"], r["status"]) for r in out["rows"]] == [(2, "new"), (3, "new"), (4, "new"), (5, "bad"), (6, "bad"), (7, "bad"), (8, "bad")]
    assert "source" in out["rows"][3]["reason"] and "not a number" in out["rows"][4]["reason"] and "future" in out["rows"][5]["reason"] and "no-such-motion" in out["rows"][6]["reason"]
    assert await _count(db_session) == 0

    real = await api.post(f"{BASE}/metrics/import", files=files, data={"dry_run": "false"}, headers=h)
    assert real.status_code == 201 and real.json()["added"] == 3 and real.json()["dry_run"] is False
    assert await _count(db_session) == 3
    got = {m["metric_key"]: m for m in (await api.get(f"{BASE}/metrics", headers=h)).json()["items"]}
    assert set(got) == {"branded_searches", "engaged_accounts", "newsletter_ctr"}
    assert (got["engaged_accounts"]["value"], got["engaged_accounts"]["source"]) == (1250, "Recotap") and got["newsletter_ctr"]["value"] == 2.5

    again = await api.post(f"{BASE}/metrics/import", files=files, data={"dry_run": "false"}, headers=h)
    assert (again.json()["added"], again.json()["duplicates"]) == (0, 3) and await _count(db_session) == 3  # the same file twice adds nothing


async def test_import_rejects_files_without_the_four_headings_and_other_roles(api, db_session):
    ceo, h = await _person(db_session, "ceo")
    await _plan(db_session, ceo)
    assert (await api.post(f"{BASE}/metrics/import", files={"file": ("m.csv", "a,b\n1,2\n", "text/csv")}, headers=h)).status_code == 422
    for role in ("marketing", "admin", "ae"):
        _, other = await _person(db_session, role)
        assert (await api.post(f"{BASE}/metrics/import", files={"file": ("m.csv", CSV, "text/csv")}, headers=other)).status_code == 403
    assert (await api.post(f"{BASE}/metrics/import", files={"file": ("m.csv", CSV, "text/csv")})).status_code == 401
