"""Tool connections (X-1) with Brevo as the first tool: keys saved sealed and never returned, Test, Dry run, the switch, the daily run writing the metric store, manual numbers
winning, a failure leaving one task, and the real Brevo client only reading. A fake stands in for Brevo: nothing here reaches it."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime
from types import SimpleNamespace

import httpx
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import func, select

from gtm.integrations.brevo import Brevo, ToolError
from gtm.modules.marketing_plan.metric_models import MetricValueRecord
from gtm.modules.tasks.repo import tasks
from gtm.modules.tool_sync import registry, service
from gtm.modules.tool_sync.models import ToolConnection, ToolSyncRun
from tests.gtm.factories import bearer, make_user, token_for
from tests.gtm.test_gtm_marketing_control import _person, _plan

BASE = "/api/v2/marketing/tools"
TODAY = date(2026, 11, 17)  # a Tuesday; the daily tool reads Monday 16 Nov


class FakeBrevo:
    def __init__(self, fail: str | None = None) -> None:
        self.fail = fail

    async def account(self):
        if self.fail:
            raise ToolError(self.fail, access=True)
        return {"companyName": "Beacon"}

    async def sent_campaigns(self, since):
        if self.fail:
            raise ToolError(self.fail, access=True)
        return [
            {
                "sentDate": "2026-11-10T09:00:00.000+00:00",
                "statistics": {
                    "globalStats": {
                        "sent": 1000,
                        "delivered": 950,
                        "uniqueViews": 380,
                        "uniqueClicks": 95,
                        "unsubscriptions": 4,
                    }
                },
            },
            {
                "sentDate": "2026-11-03T09:00:00.000+00:00",
                "statistics": {
                    "globalStats": {
                        "sent": 500,
                        "delivered": 50,
                        "uniqueViews": 20,
                        "uniqueClicks": 5,
                        "unsubscriptions": 1,
                    }
                },
            },
            {
                "sentDate": "2026-11-20T09:00:00.000+00:00",
                "statistics": {
                    "globalStats": {
                        "sent": 999,
                        "delivered": 999,
                        "uniqueViews": 999,
                        "uniqueClicks": 999,
                        "unsubscriptions": 9,
                    }
                },
            },  # after the day asked about
        ]

    async def subscribers(self):
        return 1234


@pytest.fixture
def sealed(monkeypatch):
    seal = SimpleNamespace(token_encryption_key=Fernet.generate_key().decode())
    monkeypatch.setattr(service, "get_settings", lambda: seal)
    monkeypatch.setattr("gtm.platform.secrets.get_settings", lambda: seal)


def _use(monkeypatch, fake):
    monkeypatch.setitem(registry.SPECS, "brevo", replace(registry.SPECS["brevo"], make_client=lambda values: fake))


async def _admin(db_session):
    ceo, h = await _person(db_session, "ceo")
    await _plan(db_session, ceo)
    return h


async def test_keys_are_saved_sealed_never_returned_and_the_switch_needs_them(api, db_session, sealed):
    h = await _admin(db_session)
    _, rep = await _person(db_session, "ae")
    assert (await api.get(BASE, headers=rep)).status_code == 403
    first = (await api.get(BASE, headers=h)).json()
    brevo = first["items"][0]
    assert (
        brevo["tool"] == "brevo"
        and brevo["enabled"] is False
        and brevo["ready"] is False
        and brevo["fields"][0]["saved"] is False
        and first["can_save_secrets"] is True
    )
    assert (await api.put(f"{BASE}/brevo/switch", json={"enabled": True}, headers=h)).status_code == 422
    assert (await api.put(f"{BASE}/brevo/values", json={"values": {"nope": "x"}}, headers=h)).status_code == 422
    saved = await api.put(f"{BASE}/brevo/values", json={"values": {"api_key": "xkeysib-SECRET123"}}, headers=h)
    assert (
        saved.status_code == 200
        and saved.json()["ready"] is True
        and saved.json()["fields"][0]["saved"] is True
        and saved.json()["fields"][0]["value"] is None
    )
    assert "SECRET123" not in saved.text and "SECRET123" not in (await api.get(BASE, headers=h)).text
    assert "SECRET123" not in (await service.row_of(db_session, "brevo")).secrets  # sealed in the table
    assert (await api.put(f"{BASE}/brevo/switch", json={"enabled": True}, headers=h)).json()["enabled"] is True


async def test_a_key_is_refused_without_an_encryption_key(api, db_session, monkeypatch):
    h = await _admin(db_session)
    monkeypatch.setattr(service, "get_settings", lambda: SimpleNamespace(token_encryption_key=""))
    assert (await api.get(BASE, headers=h)).json()["can_save_secrets"] is False
    assert (await api.put(f"{BASE}/brevo/values", json={"values": {"api_key": "k"}}, headers=h)).status_code == 422


def _pin_clock(monkeypatch, day: date) -> None:
    """The dry run reads 'today' from the real clock (service.datetime.now). Pin it, so the fake campaigns below (3, 10 and 20 Nov 2026: two inside the last 30 days, one after the asked day) mean the same on any real date."""

    class Pinned(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(day.year, day.month, day.day, 12, 0, tzinfo=tz or UTC)

    monkeypatch.setattr(service, "datetime", Pinned)


async def test_test_and_dry_run_read_and_keep_nothing(api, db_session, sealed, monkeypatch):
    _pin_clock(monkeypatch, TODAY)  # the day the daily run is asked about too: the asked day is Mon 16 Nov
    h = await _admin(db_session)
    await api.put(f"{BASE}/brevo/values", json={"values": {"api_key": "k"}}, headers=h)
    _use(monkeypatch, FakeBrevo())
    assert (await api.post(f"{BASE}/brevo/test", headers=h)).json() == {"ok": True, "message": "working: Beacon"}
    dry = (await api.post(f"{BASE}/brevo/dry-run", headers=h)).json()
    assert (
        dry["written"] == 8 and dry["numbers"]["brevo_subscribers"] == 1234 and dry["numbers"]["brevo_30d_sent"] == 1500
    )
    assert await db_session.scalar(select(func.count()).select_from(MetricValueRecord)) == 0
    _use(monkeypatch, FakeBrevo(fail="Brevo refused the key."))
    assert (await api.post(f"{BASE}/brevo/test", headers=h)).json() == {
        "ok": False,
        "message": "Brevo refused the key.",
    }


async def test_the_daily_run_writes_once_per_day_and_manual_numbers_win(api, db_session, sealed, monkeypatch):
    h = await _admin(db_session)
    await api.put(f"{BASE}/brevo/values", json={"values": {"api_key": "k"}}, headers=h)
    _use(monkeypatch, FakeBrevo())
    assert (await service.scheduled(db_session, TODAY))["brevo"] == "off"  # switched off: no call and no run row at all
    assert await db_session.scalar(select(func.count()).select_from(ToolSyncRun)) == 0
    assert await db_session.scalar(select(func.count()).select_from(MetricValueRecord)) == 0
    await api.put(f"{BASE}/brevo/switch", json={"enabled": True}, headers=h)
    db_session.add(
        MetricValueRecord(
            metric_key="brevo_subscribers",
            value=7,
            as_of=service._as_of(registry.SPECS["brevo"], date(2026, 11, 16)),
            source="Typed by Anu",
            unit="count",
        )
    )
    await db_session.commit()
    assert (await service.scheduled(db_session, TODAY))["brevo"] == "ok"
    rows = {
        r.metric_key: (float(r.value), r.source) for r in (await db_session.scalars(select(MetricValueRecord))).all()
    }
    assert rows["brevo_subscribers"] == (7, "Typed by Anu")  # manual wins
    assert (
        rows["brevo_30d_sent"] == (1500, "Brevo sync") and rows["brevo_30d_delivered"][0] == 1000
    )  # the campaign sent after the day is not counted
    assert rows["brevo_30d_open_rate"][0] == pytest.approx(40.0)
    assert len(rows) == 8
    await service.scheduled(db_session, TODAY)
    assert (
        await db_session.scalar(select(func.count()).select_from(MetricValueRecord)) == 8
    )  # a rerun replaces, never adds
    assert (await service.row_of(db_session, "brevo")).last_status == "ok"


async def test_a_failure_is_recorded_with_one_task_and_the_other_tools_are_not_stopped(
    api, db_session, sealed, monkeypatch
):
    h = await _admin(db_session)
    await make_user(db_session, role="admin")
    await api.put(f"{BASE}/brevo/values", json={"values": {"api_key": "k"}}, headers=h)
    await api.put(f"{BASE}/brevo/switch", json={"enabled": True}, headers=h)
    _use(monkeypatch, FakeBrevo(fail="Brevo refused the key. Save a fresh read key."))
    assert (await service.scheduled(db_session, TODAY))["brevo"] == "failed"
    await service.scheduled(db_session, date(2026, 11, 17))
    open_tasks = (
        await db_session.execute(
            select(tasks.c.description).where(tasks.c.source == "tool_sync", tasks.c.status == "open")
        )
    ).all()
    assert len(open_tasks) == 1 and "fresh read key" in open_tasks[0].description
    assert (
        await db_session.scalar(select(func.count()).select_from(ToolSyncRun).where(ToolSyncRun.status == "failed"))
    ) == 2


async def test_the_real_brevo_client_only_reads_and_does_not_leak_the_key():
    seen: list[tuple[str, str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path, request.headers.get("api-key", "")))
        if request.url.path.endswith("/emailCampaigns"):
            return httpx.Response(
                200,
                json={"campaigns": [{"sentDate": "2026-11-10T09:00:00Z", "statistics": {"globalStats": {"sent": 1}}}]},
            )
        if request.url.path.endswith("/contacts/lists"):
            return httpx.Response(200, json={"lists": [{"uniqueSubscribers": 5}, {"uniqueSubscribers": 7}]})
        return httpx.Response(200, json={"companyName": "Beacon"})

    client = Brevo("KEY-123", httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    assert (await client.account())["companyName"] == "Beacon" and await client.subscribers() == 12
    assert len(await client.sent_campaigns(date(2026, 11, 1))) == 1
    assert {m for m, _, _ in seen} == {"GET"} and {k for _, _, k in seen} == {"KEY-123"}
    refused = Brevo("KEY-123", httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(401))))
    with pytest.raises(ToolError, match="refused the key") as caught:
        await refused.account()
    assert caught.value.access and "KEY-123" not in str(caught.value)


# ---- G2 (weekly) ---------------------------------------------------------------------------------------------------------------------------------------


class FakeG2:
    async def product(self):
        return {"name": "Beacon", "star_rating": 4.6, "review_count": 31}

    async def review_days(self):
        return [date(2026, 11, 12), date(2026, 11, 10), date(2026, 11, 3)]  # two in the week of 9 Nov, one before it

    async def reviews(self):
        return []  # no reviewer companies: nothing for the ask-closing half to match


async def test_g2_needs_both_fields_reads_weekly_on_tuesdays_and_counts_the_new_reviews(
    api, db_session, sealed, monkeypatch
):
    h = await _admin(db_session)
    g2 = next(t for t in (await api.get(BASE, headers=h)).json()["items"] if t["tool"] == "g2")
    assert [f["name"] for f in g2["fields"]] == ["api_token", "product_id", "display_name"] and g2["cadence"] == "weekly"  # display_name: the optional name every card carries
    saved = (await api.put(f"{BASE}/g2/values", json={"values": {"api_token": "g2-SECRET"}}, headers=h)).json()
    assert saved["ready"] is False and "g2-SECRET" not in str(saved)  # the id is still missing
    assert (await api.put(f"{BASE}/g2/switch", json={"enabled": True}, headers=h)).status_code == 422
    done = (await api.put(f"{BASE}/g2/values", json={"values": {"product_id": "12345"}}, headers=h)).json()
    assert done["ready"] is True and [f["value"] for f in done["fields"]] == [
        None,
        "12345",
        None,  # the optional name nobody typed
    ]  # the id shows, the token never does
    monkeypatch.setitem(registry.SPECS, "g2", replace(registry.SPECS["g2"], make_client=lambda values: FakeG2()))
    await api.put(f"{BASE}/g2/switch", json={"enabled": True}, headers=h)
    assert "g2" not in await service.scheduled(
        db_session, date(2026, 11, 18)
    )  # a Wednesday: weekly tools wait for Tuesday
    assert (await service.scheduled(db_session, TODAY))["g2"] == "ok"
    rows = {
        (r.metric_key, r.as_of.date()): float(r.value)
        for r in (
            await db_session.scalars(select(MetricValueRecord).where(MetricValueRecord.metric_key.like("g2_%")))
        ).all()
    }
    assert (
        rows[("g2_review_count", date(2026, 11, 15))] == 31
        and rows[("g2_rating", date(2026, 11, 15))] == 4.6
        and rows[("g2_new_reviews", date(2026, 11, 15))] == 2
    )  # true for the week's Sunday
    assert len(rows) == 15  # three numbers for each of the latest week and the four before it (catch-up of a first run)


async def test_the_real_g2_client_only_reads_and_names_a_wrong_token_or_id(db_session):
    from gtm.integrations.g2 import G2

    seen: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.headers.get("authorization", "")))
        if request.url.path.endswith("/survey-responses"):
            return httpx.Response(200, json={"data": [{"attributes": {"submitted_at": "2026-11-10T08:00:00Z"}}]})
        return httpx.Response(200, json={"data": {"attributes": {"name": "Beacon", "star_rating": 4.5}}})

    client = G2("TOK-1", "99", httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    assert (await client.product())["name"] == "Beacon" and await client.review_days() == [date(2026, 11, 10)]
    assert {m for m, _ in seen} == {"GET"} and {a for _, a in seen} == {"Token token=TOK-1"}
    for code, words in ((401, "refused the token"), (404, "no product with that id")):
        bad = G2("TOK-1", "99", httpx.AsyncClient(transport=httpx.MockTransport(lambda r, c=code: httpx.Response(c))))
        with pytest.raises(ToolError, match=words) as caught:
            await bad.product()
        assert "TOK-1" not in str(caught.value)


# ---- review fixes: catch-up, re-read, one task per tool, distinct provenance --------------------------------------------------------------------------


async def _g2_on(api, db_session, sealed_fixture_monkeypatch, fake):
    h = await _admin(db_session)
    await api.put(f"{BASE}/g2/values", json={"values": {"api_token": "t", "product_id": "1"}}, headers=h)
    sealed_fixture_monkeypatch.setitem(
        registry.SPECS, "g2", replace(registry.SPECS["g2"], make_client=lambda values: fake)
    )
    await api.put(f"{BASE}/g2/switch", json={"enabled": True}, headers=h)
    return h


async def test_a_weekly_tool_reads_its_last_two_weeks_again_and_not_older_ones(api, db_session, sealed, monkeypatch):
    class Rated(FakeG2):
        def __init__(self, rating):
            self.rating = rating

        async def product(self):
            return {"name": "Beacon", "star_rating": self.rating, "review_count": 31}

    await _g2_on(api, db_session, monkeypatch, Rated(4.0))
    await service.scheduled(db_session, TODAY)
    monkeypatch.setitem(registry.SPECS, "g2", replace(registry.SPECS["g2"], make_client=lambda values: Rated(4.9)))
    await service.scheduled(db_session, TODAY)
    ratings = {
        r.as_of.date(): float(r.value)
        for r in (
            await db_session.scalars(select(MetricValueRecord).where(MetricValueRecord.metric_key == "g2_rating"))
        ).all()
    }
    assert (
        ratings[date(2026, 11, 15)] == 4.9 and ratings[date(2026, 11, 8)] == 4.9
    )  # the last two weeks were read again and replaced
    assert ratings[date(2026, 11, 1)] == 4.0 and len(ratings) == 5  # older ones were not, and nothing was added twice


async def test_one_open_task_per_tool_however_many_periods_fail(api, db_session, sealed, monkeypatch):
    class Broken(FakeG2):
        async def product(self):
            raise ToolError("G2 refused the token this time.")

    await make_user(db_session, role="admin")
    await _g2_on(api, db_session, monkeypatch, Broken())
    assert (await service.scheduled(db_session, TODAY))["g2"] == "failed"
    assert (await service.scheduled(db_session, date(2026, 11, 24)))["g2"] == "failed"
    open_tasks = (
        await db_session.execute(select(tasks.c.title).where(tasks.c.source == "tool_sync", tasks.c.status == "open"))
    ).all()
    assert len(open_tasks) == 1 and "G2" in open_tasks[0].title


async def test_a_daily_snapshot_tool_is_not_filled_back_but_a_day_by_day_tool_is(api, db_session):
    brevo, g2 = registry.SPECS["brevo"], registry.SPECS["g2"]
    assert brevo.catch_up is False and await service.periods_to_run(db_session, brevo, TODAY) == [
        date(2026, 11, 16)
    ]  # an 'as of now' number cannot be read back
    daily = replace(brevo, catch_up=True)
    assert await service.periods_to_run(db_session, daily, TODAY) == [
        date(2026, 11, 12) + __import__("datetime").timedelta(days=i) for i in range(5)
    ]
    assert len(await service.periods_to_run(db_session, g2, TODAY)) == 5


def test_two_linkedin_tools_and_reddit_get_their_own_source_text():
    s = {t: service.source_text(registry.SPECS[t]) for t in ("linkedin_page", "linkedin_ads", "reddit_ads", "brevo")}
    assert s == {
        "linkedin_page": "LinkedIn page sync",
        "linkedin_ads": "LinkedIn ads sync",
        "reddit_ads": "Reddit ads sync",
        "brevo": "Brevo sync",
    }


async def test_a_row_written_under_the_old_shared_source_text_is_still_this_jobs_own(db_session):
    from datetime import datetime

    from gtm.modules.tool_sync.spec import Site

    spec = registry.SPECS["linkedin_ads"]
    as_of = datetime(2026, 11, 16)
    db_session.add(
        MetricValueRecord(metric_key="linkedin_ads_spend", value=1, as_of=as_of, source="LinkedIn sync", unit="USD")
    )
    db_session.add(
        MetricValueRecord(metric_key="linkedin_ads_clicks", value=1, as_of=as_of, source="Typed by Anu", unit="count")
    )
    await db_session.commit()
    written, skipped = await service.write_sites(
        db_session,
        spec,
        date(2026, 11, 16),
        [Site("linkedin_ads_spend", 50.0, "USD"), Site("linkedin_ads_clicks", 9.0, "count")],
    )
    assert (written, skipped) == (1, 1)  # the old-text row is replaced (now under the new text); the typed one stays
    row = await db_session.scalar(select(MetricValueRecord).where(MetricValueRecord.metric_key == "linkedin_ads_spend"))
    assert float(row.value) == 50 and row.source == "LinkedIn ads sync"


# ---- Settings has no Marketing workspace header; empty tables must still list (the Brevo card went missing on train 337) ---------------------------------


async def test_the_settings_page_gets_the_list_without_the_marketing_header_and_without_any_saved_rows(
    api, db_session, sealed
):
    ceo = token_for(await make_user(db_session, role="ceo"), "ceo")
    rep = token_for(await make_user(db_session, role="ae"), "ae")
    plain = bearer(ceo)  # exactly what the Settings page sends: no X-Workspace
    assert (await api.get(BASE, headers=bearer(rep))).status_code == 403
    first = await api.get(BASE, headers=plain)
    assert first.status_code == 200
    brevo = first.json()["items"][0]
    assert (
        brevo["tool"] == "brevo"
        and brevo["enabled"] is False
        and brevo["ready"] is False
        and brevo["fields"][0]["saved"] is False
    )
    assert {t["tool"] for t in first.json()["items"]} >= {"brevo", "g2", "linkedin_page", "youtube"}
    assert (
        await db_session.scalar(select(func.count()).select_from(ToolConnection)) == 0
    )  # reading a list saves nothing
    assert (await api.get(f"{BASE}/recotap-tier", headers=plain)).status_code == 200 and (
        await api.get(f"{BASE}/recotap-feed", headers=plain)
    ).status_code == 200
    assert await db_session.scalar(select(func.count()).select_from(ToolConnection)) == 0
    saved = await api.put(
        f"{BASE}/brevo/values", json={"values": {"api_key": "k"}}, headers=plain
    )  # writing from Settings works too
    assert saved.status_code == 200 and saved.json()["ready"] is True


# ---- the Celery worker must know every table before a sync writes (first live Brevo run failed with NoReferencedTableError on mp_metric_value.motion_id) -------


def test_the_sync_tasks_load_every_table_the_metric_store_points_at():
    import subprocess
    import sys

    code = (
        "import app.tasks.tool_sync, app.tasks.google_sync\n"
        "from gtm.platform.db import Base\n"
        "tables = Base.metadata.tables\n"
        "missing = [t for t in ('mp_motion', 'mp_metric_value', 'marketing_assets', 'asset_metrics', 'users') if t not in tables]\n"
        "assert not missing, missing\n"
        "from gtm.modules.marketing_plan.metric_models import MetricValueRecord\n"
        "MetricValueRecord.__table__.c.motion_id.foreign_keys.copy().pop().column  # resolves, or raises NoReferencedTableError\n"
        "print('ok')\n"
    )
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=600)
    assert done.returncode == 0 and "ok" in done.stdout, done.stderr[-800:]


async def test_the_failure_task_is_closed_by_the_next_good_run(api, db_session, sealed, monkeypatch):
    h = await _admin(db_session)
    await make_user(db_session, role="admin")
    await api.put(f"{BASE}/brevo/values", json={"values": {"api_key": "k"}}, headers=h)
    await api.put(f"{BASE}/brevo/switch", json={"enabled": True}, headers=h)
    _use(monkeypatch, FakeBrevo(fail="Brevo refused the key."))
    assert (await service.scheduled(db_session, TODAY))["brevo"] == "failed"
    open_now = (await db_session.execute(select(tasks.c.id).where(tasks.c.source == "tool_sync", tasks.c.status == "open"))).all()
    assert len(open_now) == 1
    _use(monkeypatch, FakeBrevo())
    assert (await service.scheduled(db_session, date(2026, 11, 18)))["brevo"] == "ok"
    rows = (await db_session.execute(select(tasks.c.status, tasks.c.completed_at).where(tasks.c.source == "tool_sync"))).all()
    assert [r.status for r in rows] == ["completed"] and rows[0].completed_at is not None  # done by the good run; nobody had to close it


# ---- Video tool placeholder (C29-1) --------------------------------------------------------------------------------------------------------------------


async def test_the_video_tool_card_keeps_a_key_contacts_nothing_and_says_no_tool_is_chosen(api, db_session, sealed):
    h = await _admin(db_session)
    video = next(t for t in (await api.get(BASE, headers=h)).json()["items"] if t["tool"] == "video")
    assert video["label"] == "Video tool (not chosen yet)" and video["enabled"] is False and video["ready"] is False
    assert [f["name"] for f in video["fields"]] == ["api_key", "display_name"] and video["fields"][0]["secret"] is True
    saved = (await api.put(f"{BASE}/video/values", json={"values": {"api_key": "VID-SECRET"}}, headers=h)).json()
    assert saved["ready"] is True and "VID-SECRET" not in str(saved)  # write-only
    tested = (await api.post(f"{BASE}/video/test", headers=h)).json()
    assert tested["ok"] is False and "No tool chosen yet" in tested["message"]
    dry = (await api.post(f"{BASE}/video/dry-run", headers=h)).json()
    assert dry["numbers"] == {} and dry["written"] == 0  # a run reads nothing
