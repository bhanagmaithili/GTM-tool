"""Tool connections (X-1) with Brevo as the first tool: keys saved sealed and never returned, Test, Dry run, the switch, the daily run writing the metric store, manual numbers
winning, a failure leaving one task, and the real Brevo client only reading. A fake stands in for Brevo: nothing here reaches it."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from types import SimpleNamespace

import httpx
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import func, select

from gtm.integrations.brevo import Brevo, ToolError
from gtm.modules.marketing_plan.metric_models import MetricValueRecord
from gtm.modules.tasks.repo import tasks
from gtm.modules.tool_sync import registry, service
from gtm.modules.tool_sync.models import ToolSyncRun
from tests.gtm.factories import make_user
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


async def test_test_and_dry_run_read_and_keep_nothing(api, db_session, sealed, monkeypatch):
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
    assert (await service.scheduled(db_session, TODAY))["brevo"] == "off"  # switched off: no call, a skipped run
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


async def test_g2_needs_both_fields_reads_weekly_on_tuesdays_and_counts_the_new_reviews(
    api, db_session, sealed, monkeypatch
):
    h = await _admin(db_session)
    g2 = next(t for t in (await api.get(BASE, headers=h)).json()["items"] if t["tool"] == "g2")
    assert [f["name"] for f in g2["fields"]] == ["api_token", "product_id"] and g2["cadence"] == "weekly"
    saved = (await api.put(f"{BASE}/g2/values", json={"values": {"api_token": "g2-SECRET"}}, headers=h)).json()
    assert saved["ready"] is False and "g2-SECRET" not in str(saved)  # the id is still missing
    assert (await api.put(f"{BASE}/g2/switch", json={"enabled": True}, headers=h)).status_code == 422
    done = (await api.put(f"{BASE}/g2/values", json={"values": {"product_id": "12345"}}, headers=h)).json()
    assert done["ready"] is True and [f["value"] for f in done["fields"]] == [
        None,
        "12345",
    ]  # the id shows, the token never does
    monkeypatch.setitem(registry.SPECS, "g2", replace(registry.SPECS["g2"], make_client=lambda values: FakeG2()))
    await api.put(f"{BASE}/g2/switch", json={"enabled": True}, headers=h)
    assert "g2" not in await service.scheduled(
        db_session, date(2026, 11, 18)
    )  # a Wednesday: weekly tools wait for Tuesday
    assert (await service.scheduled(db_session, TODAY))["g2"] == "ok"
    rows = {
        r.metric_key: (float(r.value), r.as_of.date())
        for r in (
            await db_session.scalars(select(MetricValueRecord).where(MetricValueRecord.metric_key.like("g2_%")))
        ).all()
    }
    assert rows == {
        "g2_review_count": (31, date(2026, 11, 15)),
        "g2_rating": (4.6, date(2026, 11, 15)),
        "g2_new_reviews": (2, date(2026, 11, 15)),
    }  # true for the week's Sunday


async def test_the_real_g2_client_only_reads_and_names_a_wrong_token_or_id(db_session):
    from gtm.integrations.g2 import G2

    seen: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.headers.get("authorization", "")))
        if request.url.path.endswith("/reviews"):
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
