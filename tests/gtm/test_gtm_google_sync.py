"""Google sync (M2): a week from Search Console and GA4 lands on the matching assets and the site totals, a rerun changes nothing, manual numbers win, a dry run writes nothing,
the switch off does nothing, a failure leaves one task, and the key is sealed. A fake client stands in for Google: nothing here reaches it."""

from __future__ import annotations

import json
from datetime import date
from types import SimpleNamespace

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import func, select

from gtm.integrations.google_reporting import GoogleReportError
from gtm.modules.google_sync import service
from gtm.modules.google_sync.indexing import check_indexing
from gtm.modules.google_sync.matcher import page_key
from gtm.modules.google_sync.models import GoogleSyncRun
from gtm.modules.marketing_assets.metrics_models import AssetMetric
from gtm.modules.marketing_plan.metric_models import MetricValueRecord
from gtm.modules.tasks.repo import tasks
from tests.gtm.factories import bearer, make_user, token_for

WEEK = date(2026, 11, 9)  # a Monday
ASSETS = "/api/v2/marketing/assets"


class Fake:
    def __init__(self, fail: str | None = None, any_week: bool = False) -> None:
        self.calls, self.fail, self.any_week = 0, fail, any_week

    async def search_analytics(self, site, start, end, *, dimensions, exclude_query_regex=None):
        self.calls += 1
        if self.fail:
            raise GoogleReportError(self.fail, status=403, access=True)
        assert self.any_week or (start == WEEK and end == date(2026, 11, 15) and site == "sc-domain:beacon.li")
        if not dimensions:
            return [{"clicks": 50 if exclude_query_regex else 90, "impressions": 2000, "ctr": 0.045, "position": 12.0}]
        if exclude_query_regex:
            return [
                {"keys": ["https://beacon.li/big-book"], "clicks": 20, "impressions": 500, "ctr": 0.04, "position": 9.0}
            ]
        return [
            {"keys": ["https://beacon.li/big-book"], "clicks": 30, "impressions": 600, "ctr": 0.05, "position": 8.0},
            {
                "keys": ["https://www.beacon.li/big-book/?utm=x"],
                "clicks": 10,
                "impressions": 200,
                "ctr": 0.05,
                "position": 12.0,
            },  # the same page, another spelling
            {"keys": ["https://beacon.li/no-asset"], "clicks": 5, "impressions": 100, "ctr": 0.05, "position": 20.0},
        ]

    async def ga4_report(self, property_id, start, end, *, dimensions, metrics, dimension_filter=None):
        self.calls += 1
        if self.fail:
            raise GoogleReportError(self.fail, status=403, access=True)
        assert property_id == "485816560"
        if dimensions == ["pagePath"]:
            return [
                {"pagePath": "/big-book/", "screenPageViews": 55.0},
                {"pagePath": "/elsewhere", "screenPageViews": 3.0},
            ]
        if dimensions == ["newVsReturning"]:
            return [{"newVsReturning": "new", "sessions": 600.0}, {"newVsReturning": "returning", "sessions": 100.0}]
        if dimensions == ["sessionCampaignName"]:
            return [
                {"sessionCampaignName": "Q4 Launch", "sessions": 50.0, "keyEvents": 5.0},
                {"sessionCampaignName": "(not set)", "sessions": 900.0, "keyEvents": 1.0},
            ]
        if dimensions == ["sessionSource"] and "orGroup" in dimension_filter:  # A10-4: sessions from the review directories
            assert {e["filter"]["stringFilter"]["value"] for e in dimension_filter["orGroup"]["expressions"]} == {"g2.com", "capterra.com", "gartner.com"}
            return [{"sessionSource": "www.g2.com", "sessions": 20.0}, {"sessionSource": "g2.com", "sessions": 5.0}, {"sessionSource": "reviews.capterra.com", "sessions": 7.0}]
        if dimensions == ["sessionSource"]:  # A7-2: Reddit referral sessions
            assert dimension_filter["filter"]["stringFilter"]["value"] == "reddit"
            return [{"sessionSource": "reddit.com", "sessions": 30.0}, {"sessionSource": "out.reddit.com", "sessions": 12.0}]
        if dimensions == ["eventName"]:
            values = dimension_filter["filter"]["inListFilter"]["values"]
            assert {"book_a_demo", "generate_lead", "roi_calculator_submit"} <= set(values)
            return [
                {"eventName": "book_a_demo", "eventCount": 3.0},
                {"eventName": "generate_lead", "eventCount": 5.0},
                {"eventName": "roi_calc_done", "eventCount": 12.0},
            ]
        if not dimensions:
            return [{"sessions": 700.0, "keyEvents": 14.0}]
        return [
            {"landingPage": "/big-book/", "sessions": 120.0, "keyEvents": 6.0},
            {"landingPage": "(not set)", "sessions": 9.0, "keyEvents": 0.0},
        ]

    async def inspect_url(self, site, url):
        self.calls += 1
        if self.fail:
            raise GoogleReportError(self.fail, status=403, access=True)
        return {"verdict": "PASS", "coverageState": "Submitted and indexed"}


async def _asset(api, db_session, url="https://beacon.li/big-book"):
    mkt = token_for(await make_user(db_session, role="marketing"), "marketing")
    made = await api.post(ASSETS, json={"title": "Big Book", "kind": "post", "url": url}, headers=bearer(mkt))
    assert made.status_code == 201
    return made.json()["id"]


async def _rows(db_session):
    return {(r.source, r.metric): float(r.value) for r in (await db_session.scalars(select(AssetMetric))).all()}


async def test_week_lands_on_the_asset_and_the_site_and_a_rerun_changes_nothing(api, db_session):
    await _asset(api, db_session)
    first = await service.sync_week(db_session, Fake(), WEEK, dry_run=False)
    assert (first.pages_read, first.pages_matched) == (
        3,
        1,
    )  # big-book (both spellings), no-asset and elsewhere (page views only); (not set) is not a page
    assert [u.page for u in first.unmatched] == ["beacon.li/no-asset", "beacon.li/elsewhere"]
    rows = await _rows(db_session)
    assert (
        rows[("search_console", "clicks")] == 40
        and rows[("search_console", "impressions")] == 800
        and rows[("search_console", "ctr")] == 0.05
    )
    assert rows[("search_console", "position")] == pytest.approx(9.0)  # weighted by impressions
    assert (
        rows[("search_console", "nonbrand_clicks")] == 20
        and rows[("ga4", "sessions")] == 120
        and rows[("ga4", "key_events")] == 6
    )  # the GA4 path matched the full URL
    site = {
        r.metric_key: (float(r.value), r.source) for r in (await db_session.scalars(select(MetricValueRecord))).all()
    }
    assert (
        site["search_console_clicks"] == (90, "Google sync (Search Console)")
        and site["search_console_nonbrand_clicks"][0] == 50
    )
    assert (
        site["search_console_ctr"][0] == pytest.approx(4.5)
        and site["ga4_sessions"] == (700, "Google sync (GA4)")
        and site["ga4_key_events"][0] == 14
    )
    assert (
        site["ga4_return_visit_share"][0] == pytest.approx(100 / 700 * 100) and site["ga4_sessions_returning"][0] == 100
    )  # B16-3
    assert site["ga4_campaign_q4_launch_key_events"][0] == 5 and not any(
        "not_set" in k for k in site
    )  # per campaign, "(not set)" left out
    assert "ga4_calculator_completions" not in site  # no calculator event name saved
    assert (
        site["ga4_event_book_a_demo"][0] == 3 and site["ga4_event_generate_lead"][0] == 5
    )  # the named events are counted whether or not GA4 marks them
    assert site["ga4_event_roi_calculator_submit"][0] == 0  # a name with no event that week reads 0, not no value
    assert site["reddit_referral_sessions"][0] == 42  # A7-2: Reddit referral sessions
    assert (site["ga4_referral_sessions_g2"][0], site["ga4_referral_sessions_capterra"][0], site["ga4_referral_sessions_gartner"][0]) == (25, 7, 0)  # A10-4: a real 0 for a directory GA4 saw none from
    assert rows[("ga4", "page_views")] == 55  # C28-3: views of the asset's own page, "/big-book/" matched the asset
    again = await service.sync_week(db_session, Fake(), WEEK, dry_run=False)
    assert again.page_rows_written == first.page_rows_written and await _rows(db_session) == rows
    assert (
        await db_session.scalar(select(func.count()).select_from(MetricValueRecord)) == 19
    )  # 7 totals + 3 return-visit numbers + 2 for the campaign + 3 named events + 1 Reddit sessions; replaced in place, not added


async def test_the_calculator_event_the_indexing_check_and_a_refused_inspection(api, db_session):
    asset_id = await _asset(api, db_session)
    (await service.settings_row(db_session)).calculator_event = "roi_calc_done"
    await db_session.commit()
    result = await service.sync_week(db_session, Fake(), WEEK, dry_run=False)  # A9-3
    assert result.site["ga4_calculator_completions"] == 12
    counts = await check_indexing(db_session, Fake(), "sc-domain:beacon.li", WEEK, dry_run=False)  # A5-4
    assert counts["checked"] == 1 and counts["indexed"] == 1
    rows = {
        (r.source, r.metric): float(r.value)
        for r in (await db_session.scalars(select(AssetMetric).where(AssetMetric.asset_id == asset_id))).all()
    }
    assert rows[("search_console", "indexed")] == 1
    share = await db_session.scalar(
        select(MetricValueRecord.value).where(MetricValueRecord.metric_key == "search_console_indexed_share")
    )
    assert float(share) == 100
    dry = await check_indexing(db_session, Fake(), "sc-domain:beacon.li", date(2026, 11, 16), dry_run=True)
    assert (
        dry["checked"] == 1
        and await db_session.scalar(
            select(func.count()).select_from(AssetMetric).where(AssetMetric.metric == "indexed")
        )
        == 1
    )  # the dry run kept nothing

    class Quota(Fake):
        async def inspect_url(self, site, url):
            raise GoogleReportError("quota", status=429)

    assert (await check_indexing(db_session, Quota(), "sc-domain:beacon.li", WEEK, dry_run=True))["stopped"].startswith(
        "Google's daily"
    )


async def test_manual_numbers_win_and_a_dry_run_writes_nothing(api, db_session):
    asset_id = await _asset(api, db_session)
    mkt = token_for(await make_user(db_session, role="marketing"), "marketing")
    typed = await api.post(
        f"{ASSETS}/{asset_id}/metrics",
        json={
            "week_start": "2026-11-09",
            "source": "search_console",
            "metrics": [{"metric": "clicks", "value": "999"}],
        },
        headers=bearer(mkt),
    )
    assert typed.status_code in (200, 201)
    db_session.add(
        MetricValueRecord(
            metric_key="ga4_sessions", value=1, as_of=service._as_of(WEEK), source="Typed by Anu", unit="count"
        )
    )
    await db_session.commit()
    dry = await service.sync_week(db_session, Fake(), WEEK, dry_run=True)
    assert dry.dry_run and dry.page_rows_skipped_manual == 1 and dry.site_rows_skipped_manual == 1
    assert await db_session.scalar(select(func.count()).select_from(AssetMetric)) == 1  # the dry run kept nothing
    real = await service.sync_week(db_session, Fake(), WEEK, dry_run=False)
    assert real.page_rows_skipped_manual == 1
    assert (await _rows(db_session))[("search_console", "clicks")] == 999  # the typed number stayed
    assert (
        float(
            await db_session.scalar(
                select(MetricValueRecord.value).where(MetricValueRecord.metric_key == "ga4_sessions")
            )
        )
        == 1
    )


async def test_off_does_nothing_and_a_failure_leaves_one_task(api, db_session, monkeypatch):
    fake = Fake()
    assert (await service.scheduled(db_session, lambda key: fake, date(2026, 11, 17)))[
        "status"
    ] == "off" and fake.calls == 0
    assert await db_session.scalar(select(func.count()).select_from(GoogleSyncRun)) == 0  # off records nothing at all
    monkeypatch.setattr(service, "stored_key", _key)
    (await service.settings_row(db_session)).enabled = True
    await db_session.commit()
    await make_user(db_session, role="admin")
    bad = Fake(fail="Google refused the report: add the service account's email as a user of that property.")
    out = await service.scheduled(db_session, lambda key: bad, date(2026, 11, 17))
    assert out["status"] == "failed"
    await service.scheduled(db_session, lambda key: bad, date(2026, 11, 17))
    open_tasks = (
        await db_session.execute(
            select(tasks.c.title, tasks.c.description).where(tasks.c.source == "google_sync", tasks.c.status == "open")
        )
    ).all()
    assert len(open_tasks) == 1 and "add the service account" in open_tasks[0].description
    assert (await service.settings_row(db_session)).last_status == "failed"


async def _key(session):
    return {"client_email": "sync@x.iam.gserviceaccount.com", "private_key": "unused"}


async def test_the_key_is_refused_without_an_encryption_key_and_stored_sealed_with_one(db_session, monkeypatch):
    text = json.dumps(
        {
            "type": "service_account",
            "client_email": "sync@x.iam.gserviceaccount.com",
            "private_key": "-----BEGIN PRIVATE KEY-----\nabc\n-----END PRIVATE KEY-----\n",
        }
    )
    monkeypatch.setattr(service, "get_settings", lambda: SimpleNamespace(token_encryption_key=""))
    with pytest.raises(Exception, match="encryption key"):
        await service.save_key(db_session, text)
    sealed = SimpleNamespace(token_encryption_key=Fernet.generate_key().decode())
    monkeypatch.setattr(service, "get_settings", lambda: sealed)
    monkeypatch.setattr("gtm.platform.secrets.get_settings", lambda: sealed)
    assert await service.save_key(db_session, text) == "sync@x.iam.gserviceaccount.com"
    row = await service.settings_row(db_session)
    assert (
        row.service_account_key.startswith("fernet:")
        and "PRIVATE KEY" not in row.service_account_key
        and row.enabled is False
    )
    assert (await service.stored_key(db_session))["client_email"] == "sync@x.iam.gserviceaccount.com"
    with pytest.raises(Exception, match="not a service account"):
        await service.save_key(db_session, json.dumps({"type": "authorized_user"}))


def test_one_matcher_for_search_console_urls_and_ga4_paths():
    assert (
        page_key("https://www.beacon.li/Big-Book/?x=1#top", "beacon.li")
        == page_key("/big-book", "beacon.li")
        == "beacon.li/big-book"
    )
    assert page_key("/", "beacon.li") == "beacon.li" and page_key("(not set)", "beacon.li") is None
    assert (
        page_key("https://other.com/big-book", "beacon.li") is None
        and page_key("https://beacon.li.evil.com/x", "beacon.li") is None
    )


async def test_the_real_client_only_reads_and_never_shows_the_key():
    import httpx
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    from gtm.integrations.google_reporting import GoogleReporting

    pem = (
        rsa.generate_private_key(public_exponent=65537, key_size=2048)
        .private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
        .decode()
    )
    seen: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, str(request.url)))
        if "oauth2" in str(request.url):
            return httpx.Response(200, json={"access_token": "t", "expires_in": 3600})
        if "analyticsdata" in str(request.url):
            return httpx.Response(
                200,
                json={
                    "rows": [{"dimensionValues": [{"value": "/x"}], "metricValues": [{"value": "3"}, {"value": "1"}]}],
                    "rowCount": 1,
                },
            )
        return httpx.Response(
            200,
            json={
                "rows": [{"keys": ["https://beacon.li/x"], "clicks": 1, "impressions": 2, "ctr": 0.5, "position": 3}]
            },
        )

    client = GoogleReporting(
        {"client_email": "s@x.iam", "private_key": pem}, httpx.AsyncClient(transport=httpx.MockTransport(handler))
    )
    assert (
        await client.search_analytics(
            "sc-domain:beacon.li", WEEK, date(2026, 11, 15), dimensions=["page"], exclude_query_regex="a|b"
        )
    )[0]["clicks"] == 1
    assert await client.ga4_report(
        "485816560", WEEK, date(2026, 11, 15), dimensions=["landingPage"], metrics=["sessions", "keyEvents"]
    ) == [{"landingPage": "/x", "sessions": 3.0, "keyEvents": 1.0}]
    assert all(method == "POST" for method, _ in seen) and any(
        "sites/sc-domain%3Abeacon.li/searchAnalytics/query" in url for _, url in seen
    )

    refused = GoogleReporting(
        {"client_email": "s@x.iam", "private_key": pem},
        httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda r: httpx.Response(200, json={"access_token": "t"})
                if "oauth2" in str(r.url)
                else httpx.Response(403)
            )
        ),
    )
    with pytest.raises(GoogleReportError, match="add the service account's email") as caught:
        await refused.ga4_report("1", WEEK, WEEK, dimensions=[], metrics=["sessions"])
    assert caught.value.access and "PRIVATE KEY" not in str(caught.value)


# ---- the Control panel screen (step 2) ----------------------------------------------------------------------------------------------------------------

BASE = "/api/v2/marketing/control/google-sync"
KEY_TEXT = json.dumps(
    {
        "type": "service_account",
        "client_email": "sync@x.iam.gserviceaccount.com",
        "private_key": "-----BEGIN PRIVATE KEY-----\nSECRETSECRET\n-----END PRIVATE KEY-----\n",
    }
)


async def test_the_screen_is_for_marketing_admins_and_never_returns_the_key(api, db_session, monkeypatch):
    from tests.gtm.test_gtm_marketing_control import _person, _plan

    ceo, h = await _person(db_session, "ceo")
    await _plan(db_session, ceo)
    _, rep = await _person(db_session, "ae")
    assert (await api.get(BASE, headers=rep)).status_code == 403
    first = (await api.get(BASE, headers=h)).json()
    assert (
        first["enabled"] is False
        and first["has_key"] is False
        and first["gsc_site"] == "sc-domain:beacon.li"
        and first["ga4_property"] == "485816560"
    )
    assert (await api.put(f"{BASE}/switch", json={"enabled": True}, headers=h)).status_code == 422  # no key yet
    sealed = SimpleNamespace(token_encryption_key=Fernet.generate_key().decode())
    monkeypatch.setattr(service, "get_settings", lambda: sealed)
    monkeypatch.setattr("gtm.platform.secrets.get_settings", lambda: sealed)
    saved = await api.put(f"{BASE}/key", json={"key": KEY_TEXT}, headers=h)
    assert (
        saved.status_code == 200
        and saved.json()["service_account_email"] == "sync@x.iam.gserviceaccount.com"
        and saved.json()["has_key"] is True
    )
    assert "SECRETSECRET" not in saved.text and "SECRETSECRET" not in (await api.get(BASE, headers=h)).text
    assert (await api.put(f"{BASE}/switch", json={"enabled": True}, headers=h)).json()["enabled"] is True
    assert (await api.put(f"{BASE}/switch", json={"enabled": False}, headers=h)).json()["enabled"] is False
    assert (await api.put(f"{BASE}/key", json={"key": '{"type": "authorized_user"}'}, headers=h)).status_code == 422


async def test_test_connection_and_dry_run_read_only(api, db_session, monkeypatch):
    from tests.gtm.test_gtm_marketing_control import _person, _plan

    ceo, h = await _person(db_session, "ceo")
    await _plan(db_session, ceo)
    assert (await api.post(f"{BASE}/test", headers=h)).status_code == 422  # no key saved
    await _asset(api, db_session)
    sealed = SimpleNamespace(token_encryption_key=Fernet.generate_key().decode())
    monkeypatch.setattr(service, "get_settings", lambda: sealed)
    monkeypatch.setattr("gtm.platform.secrets.get_settings", lambda: sealed)
    await api.put(f"{BASE}/key", json={"key": KEY_TEXT}, headers=h)
    refused = Fake(fail="Google refused the report: add the service account's email as a user of that property.")
    monkeypatch.setattr(service, "make_client", lambda key: refused)
    tested = (await api.post(f"{BASE}/test", headers=h)).json()
    assert "add the service account" in tested["search_console"] and "add the service account" in tested["ga4"]
    monkeypatch.setattr(service, "make_client", lambda key: Fake())
    assert (
        await api.post(f"{BASE}/dry-run", json={"week_start": "2026-11-10"}, headers=h)
    ).status_code == 422  # not a Monday
    dry = await api.post(f"{BASE}/dry-run", json={"week_start": "2026-11-09"}, headers=h)
    assert (
        dry.status_code == 200
        and dry.json()["dry_run"] is True
        and dry.json()["pages_matched"] == 1
        and dry.json()["site"]["ga4_sessions"] == 700
    )
    assert await db_session.scalar(select(func.count()).select_from(AssetMetric)) == 0  # nothing kept


# ---- step 3: the Tuesday job and the backfill ---------------------------------------------------------------------------------------------------------


async def test_the_tuesday_beat_is_registered_for_11_ist_and_the_backfill_goes_three_weeks_at_a_time(
    api, db_session, monkeypatch
):
    from app.celery_app import celery_app
    from tests.gtm.test_gtm_marketing_control import _person, _plan

    entry = celery_app.conf.beat_schedule["google-sync-weekly"]
    assert (
        entry["task"] == "app.tasks.google_sync.weekly_sync"
        and 2 in entry["schedule"].day_of_week
        and 5 in entry["schedule"].hour
        and 30 in entry["schedule"].minute
    )  # Tuesday 05:30 UTC

    ceo, h = await _person(db_session, "ceo")
    await _plan(db_session, ceo)
    await _asset(api, db_session)
    sealed = SimpleNamespace(token_encryption_key=Fernet.generate_key().decode())
    monkeypatch.setattr(service, "get_settings", lambda: sealed)
    monkeypatch.setattr("gtm.platform.secrets.get_settings", lambda: sealed)
    await api.put(f"{BASE}/key", json={"key": KEY_TEXT}, headers=h)
    fake = Fake(any_week=True)
    monkeypatch.setattr(service, "make_client", lambda key: fake)
    dry = (await api.post(f"{BASE}/backfill", json={"weeks": 5}, headers=h)).json()
    assert dry["dry_run"] is True and dry["missing"] == 5 and len(dry["previews"]) == 3 and dry["done"] == []
    assert await db_session.scalar(select(func.count()).select_from(GoogleSyncRun)) == 0
    first = (await api.post(f"{BASE}/backfill", json={"weeks": 5, "dry_run": False}, headers=h)).json()
    assert len(first["done"]) == 3 and first["remaining"] == 2 and first["failed"] is None
    assert first["done"] == sorted(first["done"])  # oldest first
    second = (await api.post(f"{BASE}/backfill", json={"weeks": 5, "dry_run": False}, headers=h)).json()
    assert len(second["done"]) == 2 and second["remaining"] == 0
    again = (await api.post(f"{BASE}/backfill", json={"weeks": 5, "dry_run": False}, headers=h)).json()
    assert again["done"] == [] and again["missing"] == 0
    kinds = {r.kind for r in (await db_session.scalars(select(GoogleSyncRun))).all()}
    assert kinds == {"backfill"}


async def test_reread_reads_the_last_two_finished_weeks_now_writes_the_ga4_event_keys_and_never_overwrites_a_typed_number(api, db_session, monkeypatch):
    from datetime import UTC, datetime, timedelta

    from tests.gtm.test_gtm_marketing_control import _person, _plan

    ceo, h = await _person(db_session, "ceo")
    await _plan(db_session, ceo)
    await _asset(api, db_session)
    sealed = SimpleNamespace(token_encryption_key=Fernet.generate_key().decode())
    monkeypatch.setattr(service, "get_settings", lambda: sealed)
    monkeypatch.setattr("gtm.platform.secrets.get_settings", lambda: sealed)
    nothing = await api.post(f"{BASE}/reread", headers=h)
    assert nothing.status_code == 422 and "service account key" in nothing.text  # no key: a plain refusal, nothing read
    await api.put(f"{BASE}/key", json={"key": KEY_TEXT}, headers=h)
    fake = Fake(any_week=True)
    monkeypatch.setattr(service, "make_client", lambda key: fake)
    last = service.last_full_week(datetime.now(UTC).date())
    older = last - timedelta(weeks=1)
    db_session.add(MetricValueRecord(metric_key="ga4_event_book_a_demo", value=99, unit="count", as_of=service._as_of(older), source="manual"))
    await db_session.flush()
    first = (await api.post(f"{BASE}/reread", headers=h)).json()
    assert first["weeks"] == [older.isoformat(), last.isoformat()] and first["failed"] is None
    assert first["site_rows_written"] > 0 and first["site_rows_skipped_manual"] == 1  # the typed demo count for the older week stayed
    rows = {(r.metric_key, r.as_of.date()): r for r in (await db_session.scalars(select(MetricValueRecord))).all()}
    assert rows[("ga4_event_book_a_demo", service._as_of(older).date())].value == 99
    assert rows[("ga4_event_book_a_demo", service._as_of(last).date())].value == 3 and rows[("ga4_event_generate_lead", service._as_of(last).date())].value == 5
    assert rows[("ga4_referral_sessions_g2", service._as_of(last).date())].value == 25
    assert first["page_rows_written"] == 0 and fake.calls < 40  # site numbers only: no per-page pass, no URL inspection (that took minutes)
    again = (await api.post(f"{BASE}/reread", headers=h)).json()  # one press = one run; a repeat changes nothing more
    assert again["weeks"] == first["weeks"] and again["site_rows_written"] == first["site_rows_written"]
    runs = (await db_session.scalars(select(GoogleSyncRun))).all()
    assert {r.kind for r in runs} == {"manual"} and not any(r.status == "running" for r in runs)  # the running marker is gone once it finishes
    # a fresh running row refuses a second press with a plain message; an old one (a pod restarted mid-run) is ignored
    marker = GoogleSyncRun(week_start=last, kind="manual", status="running", counts={}, started_at=datetime.now(UTC))
    db_session.add(marker)
    await db_session.flush()
    refused = await api.post(f"{BASE}/reread", headers=h)
    assert refused.status_code == 422 and "already running" in refused.text
    marker.started_at = datetime.now(UTC) - timedelta(minutes=30)
    await db_session.flush()
    assert (await api.post(f"{BASE}/reread", headers=h)).json()["weeks"] == first["weeks"]
    # a light manual run does not count as a week fully synced for the backfill
    assert last not in await service._done_weeks(db_session, last - timedelta(weeks=3))


async def test_the_scheduled_run_fills_gaps_of_the_last_four_weeks_once(api, db_session, monkeypatch):
    await _asset(api, db_session)
    monkeypatch.setattr(service, "stored_key", _key)
    (await service.settings_row(db_session)).enabled = True
    await db_session.commit()
    fake = Fake(any_week=True)
    out = await service.scheduled(
        db_session, lambda key: fake, date(2026, 11, 17)
    )  # a Tuesday: last full week starts 9 Nov
    assert out["status"] == "ok" and len(out["weeks"]) == 5 and out["weeks"][-1].startswith("2026-11-09")
    calls = fake.calls
    again = await service.scheduled(db_session, lambda key: fake, date(2026, 11, 17))
    assert (
        len(again["weeks"]) == 2 and again["weeks"][-1].startswith("2026-11-09") and fake.calls > calls
    )  # only the last two weeks are read again


# ---- review fixes: indexing host filter, one failing URL, re-read, one task, slugs ------------------------------------------------------------------------


async def _asset_at(api, db_session, url, title):
    mkt = token_for(await make_user(db_session, role="marketing"), "marketing")
    made = await api.post(ASSETS, json={"title": title, "kind": "post", "url": url}, headers=bearer(mkt))
    assert made.status_code == 201
    return made.json()["id"]


class Inspector(Fake):
    def __init__(self, bad=(), access_all=False):
        super().__init__()
        self.urls, self.bad, self.access_all = [], set(bad), access_all

    async def inspect_url(self, site, url):
        self.urls.append(url)
        if self.access_all:
            raise GoogleReportError("refused", status=403, access=True)
        if url in self.bad:
            raise GoogleReportError("not in this property", status=403, access=True)
        return {"verdict": "PASS"}


async def test_indexing_only_inspects_the_sites_own_pages_and_one_refused_url_loses_nothing(api, db_session):
    import uuid

    good = await _asset_at(api, db_session, "https://beacon.li/a", "A")
    other = await _asset_at(api, db_session, "https://beacon.li/b", "B")
    await _asset_at(api, db_session, "https://www.linkedin.com/posts/beacon-1", "Post")
    await _asset_at(api, db_session, "https://youtu.be/xyz", "Video")
    client = Inspector(bad={"https://beacon.li/b"})
    out = await check_indexing(db_session, client, "sc-domain:beacon.li", WEEK, dry_run=False)
    assert sorted(client.urls) == [
        "https://beacon.li/a",
        "https://beacon.li/b",
    ]  # LinkedIn and YouTube are never sent to Google
    assert out["off_site"] == 2 and out["checked"] == 1 and out["skipped_errors"] == 1
    rows = {
        (r.asset_id, r.metric): float(r.value)
        for r in (await db_session.scalars(select(AssetMetric).where(AssetMetric.source == "search_console"))).all()
    }
    assert (
        rows[(uuid.UUID(good), "indexed")] == 1 and rows[(uuid.UUID(other), "index_check_error")] == 1
    )  # the refused URL is recorded as checked
    await _asset_at(
        api, db_session, "https://beacon.li/c", "C"
    )  # never checked: goes before the ones checked last week
    second = Inspector()
    await check_indexing(db_session, second, "sc-domain:beacon.li", date(2026, 11, 16), dry_run=False)
    assert second.urls[0] == "https://beacon.li/c"


async def test_a_refused_url_is_only_its_own_skip_even_when_it_comes_first(api, db_session):
    for name in "abc":
        await _asset_at(api, db_session, f"https://beacon.li/{name}", name.upper())

    class FirstRefused(Inspector):
        async def inspect_url(self, site, url):
            if not self.urls:
                self.urls.append(url)
                raise GoogleReportError("not in this property", status=403, access=True)
            return await super().inspect_url(site, url)

    out = await check_indexing(db_session, FirstRefused(), "sc-domain:beacon.li", WEEK, dry_run=False)
    assert (
        out["checked"] == 2 and out["skipped_errors"] == 1
    )  # asset order is random: the first URL asked may be the refused one


async def test_three_access_refusals_and_no_success_still_raise(api, db_session):
    for name in "abcd":
        await _asset_at(api, db_session, f"https://beacon.li/{name}", name.upper())
    with pytest.raises(GoogleReportError):
        await check_indexing(db_session, Inspector(access_all=True), "sc-domain:beacon.li", WEEK, dry_run=False)


async def test_indexing_still_raises_when_the_very_first_call_is_refused(api, db_session):
    await _asset_at(api, db_session, "https://beacon.li/a", "A")
    with pytest.raises(GoogleReportError):
        await check_indexing(db_session, Inspector(access_all=True), "sc-domain:beacon.li", WEEK, dry_run=False)


async def test_a_weekly_re_read_replaces_the_first_short_read_and_one_failure_task_is_updated(
    api, db_session, monkeypatch
):
    await _asset(api, db_session)
    monkeypatch.setattr(service, "stored_key", _key)
    (await service.settings_row(db_session)).enabled = True
    await db_session.commit()
    await make_user(db_session, role="admin")
    today = date(2026, 11, 17)
    await service.scheduled(db_session, lambda key: Fake(any_week=True), today)
    sunday = service._as_of(date(2026, 11, 9))

    class Settled(Fake):
        async def ga4_report(self, property_id, start, end, *, dimensions, metrics, dimension_filter=None):
            rows = await super().ga4_report(
                property_id, start, end, dimensions=dimensions, metrics=metrics, dimension_filter=dimension_filter
            )
            return [{**r, "sessions": 900.0} for r in rows] if dimensions == [] else rows

    await service.scheduled(db_session, lambda key: Settled(any_week=True), today)
    rows = (
        await db_session.scalars(
            select(MetricValueRecord).where(
                MetricValueRecord.metric_key == "ga4_sessions", MetricValueRecord.as_of == sunday
            )
        )
    ).all()
    assert (
        len(rows) == 1 and float(rows[0].value) == 900
    )  # the last finished week was read again and replaced, not added
    older = (
        await db_session.scalars(
            select(MetricValueRecord).where(
                MetricValueRecord.metric_key == "ga4_sessions",
                MetricValueRecord.as_of == service._as_of(date(2026, 10, 12)),
            )
        )
    ).all()
    assert len(older) == 1 and float(older[0].value) == 700  # a week older than the last two is not read again
    await db_session.execute(GoogleSyncRun.__table__.delete())
    await db_session.commit()
    await service.scheduled(db_session, lambda key: Fake(fail="first problem"), today)
    await service.scheduled(db_session, lambda key: Fake(fail="second problem"), date(2026, 11, 24))
    open_tasks = (
        await db_session.execute(
            select(tasks.c.description).where(tasks.c.source == "google_sync", tasks.c.status == "open")
        )
    ).all()
    assert len(open_tasks) == 1 and open_tasks[0].description == "second problem"  # one task, the latest message


async def test_two_campaigns_that_share_their_first_fifty_characters_keep_their_own_keys():
    from gtm.modules.google_sync.sync import _ga4_extras

    long = "Q4 ABM launch for enterprise implementation teams in finance"
    a, b = f"{long} (LinkedIn)", f"{long} (Reddit)"
    assert a[:50] == b[:50]

    class Client:
        async def ga4_report(self, prop, start, end, *, dimensions, metrics, dimension_filter=None):
            if dimensions == ["sessionCampaignName"]:
                return [
                    {"sessionCampaignName": a, "sessions": 9.0, "keyEvents": 1.0},
                    {"sessionCampaignName": b, "sessions": 5.0, "keyEvents": 2.0},
                ]
            return []

    out = await _ga4_extras(Client(), "1", WEEK, WEEK, None)
    key_events = {k: v for k, v in out.items() if k.endswith("_key_events")}
    assert sorted(key_events.values()) == [1.0, 2.0] and len(key_events) == 2  # neither overwrote the other


# ---- the Google card lives on Settings > Integrations: no Marketing workspace header there (train 337 lesson) --------------------------------------------


async def test_the_google_card_routes_work_from_settings_without_the_marketing_header(api, db_session, monkeypatch):
    ceo = token_for(await make_user(db_session, role="ceo"), "ceo")
    admin = token_for(await make_user(db_session, role="admin"), "admin")  # an admin without the marketing_admin grant
    rep = token_for(await make_user(db_session, role="ae"), "ae")
    plain = bearer(ceo)  # what the Settings page sends: no X-Workspace
    for headers in (bearer(rep), bearer(admin)):
        assert (await api.get(BASE, headers=headers)).status_code == 403
        assert (await api.put(f"{BASE}/key", json={"key": KEY_TEXT}, headers=headers)).status_code == 403
    assert (await api.get(BASE, headers=plain)).json()["enabled"] is False
    sealed = SimpleNamespace(token_encryption_key=Fernet.generate_key().decode())
    monkeypatch.setattr(service, "get_settings", lambda: sealed)
    monkeypatch.setattr("gtm.platform.secrets.get_settings", lambda: sealed)
    saved = await api.put(f"{BASE}/key", json={"key": KEY_TEXT}, headers=plain)
    assert saved.status_code == 200 and saved.json()["has_key"] is True and "SECRETSECRET" not in saved.text
    assert (await api.put(f"{BASE}/switch", json={"enabled": True}, headers=plain)).json()["enabled"] is True
    assert (await api.put(f"{BASE}/switch", json={"enabled": False}, headers={**plain, "X-Workspace": "sales"})).json()[
        "enabled"
    ] is False


async def test_the_google_failure_task_is_closed_by_the_next_good_run(api, db_session, monkeypatch):
    await _asset(api, db_session)
    monkeypatch.setattr(service, "stored_key", _key)
    (await service.settings_row(db_session)).enabled = True
    await db_session.commit()
    await make_user(db_session, role="admin")
    bad = Fake(fail="Google refused the report: add the service account's email as a user of that property.")
    assert (await service.scheduled(db_session, lambda key: bad, date(2026, 11, 17)))["status"] == "failed"
    assert (
        len(
            (
                await db_session.execute(
                    select(tasks.c.id).where(tasks.c.source == "google_sync", tasks.c.status == "open")
                )
            ).all()
        )
        == 1
    )
    assert (await service.scheduled(db_session, lambda key: Fake(any_week=True), date(2026, 11, 17)))["status"] == "ok"
    rows = (await db_session.execute(select(tasks.c.status).where(tasks.c.source == "google_sync"))).all()
    assert [r.status for r in rows] == ["completed"]


class WithQueries(Fake):
    def __init__(self, fail_queries: bool = False, **kw) -> None:
        super().__init__(**kw)
        self.fail_queries = fail_queries

    async def search_analytics(self, site, start, end, *, dimensions, exclude_query_regex=None):
        if dimensions != ["page", "query"]:
            return await super().search_analytics(site, start, end, dimensions=dimensions, exclude_query_regex=exclude_query_regex)
        if self.fail_queries:
            raise GoogleReportError("Google answered 500.", status=500)
        return [
            {"keys": ["https://beacon.li/big-book", "Payroll Software"], "clicks": 6, "impressions": 300, "ctr": 0.02, "position": 4.0},
            {"keys": ["https://www.beacon.li/big-book/?utm=x", "payroll software"], "clicks": 4, "impressions": 100, "ctr": 0.04, "position": 8.0},  # same page and query, another spelling
            {"keys": ["https://beacon.li/no-asset", "erp rollout"], "clicks": 1, "impressions": 50, "ctr": 0.02, "position": 20.0},
            {"keys": ["https://beacon.li/big-book", ""], "clicks": 9, "impressions": 9, "ctr": 1.0, "position": 1.0},  # no query text: left out
        ]


async def test_the_queries_behind_each_page_are_kept_per_week_replaced_on_a_rerun_and_never_fail_the_page_sync(api, db_session):
    from gtm.modules.google_sync.models import SearchQueryRow

    await _asset(api, db_session)
    await service.sync_week(db_session, WithQueries(), WEEK, dry_run=True)
    assert await db_session.scalar(select(func.count()).select_from(SearchQueryRow)) == 0  # a dry run keeps nothing
    await service.sync_week(db_session, WithQueries(), WEEK, dry_run=False)
    await service.sync_week(db_session, WithQueries(), WEEK, dry_run=False)  # a rerun replaces the week, never doubles it
    rows = (await db_session.scalars(select(SearchQueryRow).order_by(SearchQueryRow.impressions.desc()))).all()
    assert [(r.page_key, r.query, r.clicks, r.impressions) for r in rows] == [("beacon.li/big-book", "payroll software", 10, 400), ("beacon.li/no-asset", "erp rollout", 1, 50)]
    assert round(rows[0].position, 2) == 5.0 and round(rows[0].ctr, 3) == 0.025  # position weighted by impressions, ctr recomputed
    broken = await service.sync_week(db_session, WithQueries(fail_queries=True), WEEK, dry_run=False)
    assert broken.page_rows_written > 0  # the page numbers still land
    assert await db_session.scalar(select(func.count()).select_from(SearchQueryRow)) == 2  # and the week's earlier rows are kept
