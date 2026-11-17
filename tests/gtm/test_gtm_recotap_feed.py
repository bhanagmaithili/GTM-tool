"""C25-3: Recotap's pulled accounts become numbers in the metric store (daily snapshot, manual wins) and signals on their accounts (one per kind per week, switch OFF = none kept)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace as NS

from sqlalchemy import func, select, text

from gtm.modules.intent.models import IntentSignalRecord
from gtm.modules.marketing_plan.metric_models import MetricValueRecord
from gtm.modules.recotap_feed.service import feed, numbers, signal_events
from tests.gtm.factories import bearer, make_account, make_user, token_for

NOW = datetime(2026, 11, 17, 6, 0, tzinfo=UTC)


def _row(domain, score, ads=0, site=0, moved_days=1, company_id=None):
    return NS(
        domain=domain,
        name=domain.title(),
        company_id=company_id,
        score=score,
        advertising_activity_score=ads,
        website_intent_score=site,
        last_account_date=NOW - timedelta(days=moved_days),
    )


def test_numbers_count_scored_hot_warm_and_average_and_never_call_an_unscored_account_cold():
    rows = [
        _row("a.com", 90, ads=5),
        _row("b.com", 50, site=3),
        _row("c.com", 10),
        _row("d.com", 0),
        _row("e.com", None),
    ]
    got = {s.key: s.value for s in numbers(rows)}
    assert (
        got["recotap_accounts_scored"] == 3
        and got["recotap_accounts_hot"] == 1
        and got["recotap_accounts_warm"] == 1
        and got["recotap_engaged_accounts"] == 2
    )
    assert (
        got["recotap_avg_score"] == 50
        and got["recotap_accounts_ad_active"] == 1
        and got["recotap_accounts_site_active"] == 1
    )


def test_signals_only_for_accounts_moved_this_week_one_per_kind_and_activity_date():
    rows = [_row("a.com", 90, ads=5, site=2), _row("old.com", 90, ads=5, moved_days=30), _row("quiet.com", 90)]
    events, links = signal_events(rows, NOW)
    assert (
        sorted((e.company.domain, e.type) for e in events)
        == [("a.com", "ad_engagement"), ("a.com", "high_intent_page_visit")]
        and links == {}
    )
    again, _ = signal_events(
        rows, NOW + timedelta(days=3)
    )  # the same activity date seen on another day: the same keys, counted once
    assert [e.event_id for e in events] == [e.event_id for e in again]
    # across an ISO-week boundary (Thu 12 Nov seen on Fri 13 Nov and on Mon 16 Nov): still ONE signal, because the key is the activity date, not the week
    thursday = _row("b.com", 90, ads=5, moved_days=5)
    friday, _ = signal_events([thursday], NOW - timedelta(days=4))
    monday, _ = signal_events([thursday], NOW)
    assert [e.event_id for e in friday] == [e.event_id for e in monday] and len(friday) == 1
    newer, _ = signal_events(
        [_row("b.com", 90, ads=5, moved_days=0)], NOW
    )  # later activity (a new date) is a new signal
    assert newer[0].event_id != monday[0].event_id


async def _feed_on(db_session):
    await db_session.execute(
        text(
            "INSERT INTO marketing_tool_connections (tool, enabled, settings, updated_at) VALUES ('recotap_feed', true, '{}', now()) ON CONFLICT (tool) DO UPDATE SET enabled = true"
        )
    )


async def _insert(db_session, domain, score, ads, company_id=None):
    await db_session.execute(
        text(
            "INSERT INTO recotap_accounts (id, domain, name, company_id, score, advertising_activity_score, last_account_date, source, created_at, updated_at) VALUES (:id, :d, :d, :c, :s, :a, :m, 'recotap', now(), now())"
        ),
        {
            "id": uuid.uuid4(),
            "d": domain,
            "c": company_id,
            "s": score,
            "a": ads,
            "m": NOW.replace(tzinfo=None) - timedelta(days=1),
        },
    )


async def test_the_feed_writes_numbers_even_when_signals_are_off_and_manual_numbers_win(api, db_session):
    await _insert(db_session, "acme.com", 80, 4)
    day = datetime.combine(NOW.date(), datetime.min.time())
    db_session.add(
        MetricValueRecord(metric_key="recotap_avg_score", value=1, as_of=day, source="Typed by Anu", unit="score")
    )
    await _feed_on(db_session)
    await db_session.commit()
    out = await feed(db_session, NOW)
    assert (
        out["numbers_written"] == 6
        and out["numbers_skipped_manual"] == 1
        and out["signals_off"] is True
        and out["signals_stored"] == 0
    )
    assert await db_session.scalar(select(func.count()).select_from(IntentSignalRecord)) == 0
    again = await feed(db_session, NOW)
    assert (
        again["numbers_written"] == 6
        and await db_session.scalar(select(func.count()).select_from(MetricValueRecord)) == 7
    )  # replaced in place


async def test_with_the_switch_on_a_signal_lands_on_the_account_once(api, db_session):
    admin = token_for(await make_user(db_session, role="admin"), "admin")
    account = await make_account(db_session, name="Acme", domain="acme.com")
    await _insert(db_session, "acme.com", 80, 4, company_id=account)
    await _feed_on(db_session)
    await db_session.commit()
    assert (
        await api.put("/api/v2/intent/settings", json={"marketing_signals_enabled": True}, headers=bearer(admin))
    ).status_code == 200
    first = await feed(db_session, NOW)
    assert first["signals_stored"] == 1 and first["signals_off"] is False
    second = await feed(db_session, NOW)
    assert second["signals_stored"] == 0 and second["signals_duplicate"] == 1
    assert (
        await db_session.scalar(select(IntentSignalRecord.company_id).where(IntentSignalRecord.source == "marketing"))
    ) == account


# ---- isolation inside the live classic sync ---------------------------------------------------------------------------------------------------------------


async def _run_sync(monkeypatch, feed_fn, order, break_import=False):
    import contextlib

    import app.clients.recotap as client_module
    import app.database as database
    import app.services.recotap as svc
    import app.services.recotap_activities as activities
    import app.services.recotap_deals as deals
    import gtm.modules.recotap_feed.service as feed_module
    from app.tasks import recotap as task

    def step(name):
        async def run(session, *a, **k):
            order.append(name)
            return {"done": name}

        return run

    @contextlib.asynccontextmanager
    async def fake_session():
        yield object()

    monkeypatch.setattr(client_module.RecotapClient, "configured", lambda self: True)
    monkeypatch.setattr(database, "task_session", fake_session)
    for name in (
        "pull_into_db",
        "link_recotap_accounts",
        "sync_crm_journey",
        "register_deal_stages",
        "push_crm_status",
    ):
        monkeypatch.setattr(svc, name, step(name))
    monkeypatch.setattr(activities, "push_activities", step("push_activities"))
    monkeypatch.setattr(deals, "push_deals", step("push_deals"))
    if (
        break_import
    ):  # an import error inside the feed path (a settings or circular-import problem in the classic worker)
        import sys

        monkeypatch.setitem(sys.modules, "gtm.modules.recotap_feed.service", None)
    else:
        monkeypatch.setattr(feed_module, "feed", feed_fn)
    return await task._sync(False)


async def test_a_failing_feed_never_touches_the_old_steps_and_runs_last(monkeypatch):
    order: list[str] = []

    async def broken(session):
        order.append("feed")
        raise RuntimeError("feed exploded")

    out = await _run_sync(monkeypatch, broken, order)
    assert out["status"] == "ok"  # the classic sync still reports success
    assert order == [
        "pull_into_db",
        "link_recotap_accounts",
        "sync_crm_journey",
        "register_deal_stages",
        "push_crm_status",
        "push_deals",
        "push_activities",
        "feed",
    ]  # the feed is last
    assert (
        out["feed_metrics"]["feed"] == "error"
        and "status" not in out["feed_metrics"]
        and out["pull"] == {"done": "pull_into_db"}
    )


async def test_a_slow_feed_is_cut_off_and_does_not_hold_or_fail_the_sync(monkeypatch):
    import asyncio

    from app.tasks import recotap as task

    monkeypatch.setattr(task, "FEED_TIMEOUT_SECONDS", 0.05)

    async def slow(session):
        await asyncio.sleep(5)

    out = await _run_sync(monkeypatch, slow, [])
    assert out["status"] == "ok" and out["feed_metrics"]["feed"] == "error"


async def test_the_feed_sends_nothing_to_recotap_and_with_the_switch_off_keeps_only_numbers(db_session, monkeypatch):
    import httpx

    calls: list[str] = []

    async def trap(self, *args, **kwargs):
        calls.append("http")
        raise AssertionError("the feed must not call anything")

    monkeypatch.setattr(httpx.AsyncClient, "post", trap)
    monkeypatch.setattr(httpx.AsyncClient, "get", trap)
    monkeypatch.setattr(httpx.AsyncClient, "request", trap)
    await _insert(db_session, "acme.com", 80, 4)
    await _feed_on(db_session)
    await db_session.commit()
    out = await feed(db_session, NOW)
    assert calls == [] and out["signals_off"] is True and out["signals_stored"] == 0 and out["numbers_written"] == 7
    assert await db_session.scalar(select(func.count()).select_from(IntentSignalRecord)) == 0


# ---- C25-2: the ABM tier on the existing daily push, behind a switch that is OFF ---------------------------------------------------------------------------


def test_apply_tier_sends_the_custom_field_only_and_never_a_tag():
    from app.services.recotap_tier import apply_tier

    with_field, no_key, plain, tagged = (
        {"domain": "a.com", "customFields": {"stage": "POC"}},
        {"domain": "b.com"},
        {"domain": "c.com"},
        {"domain": "d.com", "tags": ["Recotap team tag"]},
    )
    apply_tier(with_field, "Tier 1", "tierkey")
    apply_tier(
        no_key, "Tier 1", None
    )  # no custom field in Recotap: nothing is sent for the tier, and in particular no tag
    apply_tier(plain, None, "tierkey")
    apply_tier(tagged, "Tier 1", None)
    assert with_field["customFields"] == {"stage": "POC", "tierkey": "Tier 1"} and "tags" not in with_field
    assert (
        no_key == {"domain": "b.com"}
        and plain == {"domain": "c.com"}
        and tagged == {"domain": "d.com", "tags": ["Recotap team tag"]}
    )


async def test_the_daily_push_is_unchanged_with_the_switch_off_and_a_tier_goes_only_as_a_custom_field(
    api, db_session, monkeypatch
):
    from app.services import recotap_tier
    from app.services.recotap import push_crm_status

    await make_account(db_session, name="Acme", domain="acme.com", abm_tier="tier_1")
    await make_account(db_session, name="Plain", domain="plain.io")
    await db_session.commit()
    off = await push_crm_status(db_session, dry_run=True)  # the switch is off: exactly the old payloads
    assert off["abm_tier"]["accounts_with_tier"] == 0 and all(
        "ABM" not in str(r["payload"]) and "Tier" not in str(r["payload"]) for r in off["results"]
    )
    shown = await push_crm_status(
        db_session, dry_run=True, with_tier=True
    )  # a dry run, and Recotap has no tier field yet
    payloads = {r["domain"]: r["payload"] for r in shown["results"]}
    assert "tags" not in payloads["acme.com"] and "customFields" not in payloads["acme.com"]  # NO tag is ever written
    assert shown["abm_tier"] == {
        "accounts_with_tier": 1,
        "field_key": None,
        "left_out": "the field would be created on the first live run; nothing is sent until then",
    }

    async def has_field(session, client, *, create):
        return "tierkey"

    monkeypatch.setattr(recotap_tier, "resolve_tier_field_key", has_field)
    with_field = {
        r["domain"]: r["payload"] for r in (await push_crm_status(db_session, dry_run=True, with_tier=True))["results"]
    }
    assert (
        with_field["acme.com"]["customFields"] == {"tierkey": "Tier 1"}
        and "tags" not in with_field["acme.com"]
        and "customFields" not in with_field["plain.io"]
    )


async def test_a_failing_tier_lookup_leaves_the_push_and_the_session_untouched(api, db_session, monkeypatch):
    from sqlalchemy import select as sa_select
    from sqlalchemy import text as real_text

    from app.services import recotap_tier
    from app.services.recotap import push_crm_status

    await make_account(db_session, name="Acme", domain="acme.com", abm_tier="tier_1")
    await db_session.commit()
    monkeypatch.setattr(
        recotap_tier, "text", lambda query: real_text("SELECT x FROM table_that_is_not_there")
    )  # every tier read now fails in the database
    assert await recotap_tier.enabled(db_session) is False  # a savepoint: the failure is contained
    assert (await db_session.execute(sa_select(1))).scalar() == 1  # the session is not left in an aborted transaction
    out = await push_crm_status(db_session, dry_run=True, with_tier=True)
    assert out["abm_tier"]["accounts_with_tier"] == 0 and any(
        r["domain"] == "acme.com" for r in out["results"]
    )  # the push itself went on, tier left out
    assert (await db_session.execute(sa_select(1))).scalar() == 1


async def test_the_switch_is_for_marketing_admins_off_by_default_and_turns_the_tier_on(api, db_session, monkeypatch):
    from app.services import recotap_tier
    from app.services.recotap import push_crm_status
    from tests.gtm.test_gtm_marketing_control import _person, _plan

    ceo, h = await _person(db_session, "ceo")
    await _plan(db_session, ceo)
    _, rep = await _person(db_session, "ae")
    url = "/api/v2/marketing/tools/recotap-tier"
    assert (await api.get(url, headers=rep)).status_code == 403
    await make_account(db_session, name="Acme", domain="acme.com", abm_tier="tier_1")
    await db_session.commit()
    assert (await api.get(url, headers=h)).json() == {"enabled": False, "accounts_with_tier": 1}
    assert (await api.put(f"{url}/switch", json={"enabled": True}, headers=h)).json()["enabled"] is True

    async def has_field(session, client, *, create):
        return "tierkey"

    monkeypatch.setattr(recotap_tier, "resolve_tier_field_key", has_field)
    on = await push_crm_status(db_session, dry_run=True)  # no with_tier: it reads the switch
    assert {r["domain"]: r["payload"] for r in on["results"]}["acme.com"]["customFields"] == {"tierkey": "Tier 1"}
    await api.put(f"{url}/switch", json={"enabled": False}, headers=h)
    assert "tierkey" not in str((await push_crm_status(db_session, dry_run=True))["results"])


# ---- the feed's own switch, and the import isolation ---------------------------------------------------------------------------------------------------


async def test_the_feed_writes_nothing_until_its_own_switch_is_on(api, db_session):
    from tests.gtm.test_gtm_marketing_control import _person, _plan

    await _insert(db_session, "acme.com", 80, 4)
    await db_session.commit()
    off = await feed(db_session, NOW)  # no row at all: OFF
    assert off["switch_off"] is True and off["numbers_written"] == 0 and off["signals_stored"] == 0
    assert await db_session.scalar(select(func.count()).select_from(MetricValueRecord)) == 0
    ceo, h = await _person(db_session, "ceo")
    await _plan(db_session, ceo)
    _, rep = await _person(db_session, "ae")
    url = "/api/v2/marketing/tools/recotap-feed"
    assert (await api.get(url, headers=rep)).status_code == 403
    assert (await api.get(url, headers=h)).json() == {"enabled": False, "accounts_pulled": 1}
    assert (await api.put(f"{url}/switch", json={"enabled": True}, headers=h)).json()["enabled"] is True
    on = await feed(db_session, NOW)
    assert (
        on.get("switch_off") is None and on["numbers_written"] == 7 and on["signals_off"] is True
    )  # numbers land; signals still need their own switch
    await api.put(f"{url}/switch", json={"enabled": False}, headers=h)
    assert (await feed(db_session, NOW))["switch_off"] is True


async def test_an_import_error_in_the_feed_path_never_fails_the_classic_sync(monkeypatch):
    out = await _run_sync(monkeypatch, None, [], break_import=True)
    assert out["status"] == "ok" and out["feed_metrics"]["feed"] == "error"
    assert out["pull"] == {"done": "pull_into_db"}
