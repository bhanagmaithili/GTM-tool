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


def test_signals_only_for_accounts_moved_this_week_one_per_kind_and_week():
    rows = [_row("a.com", 90, ads=5, site=2), _row("old.com", 90, ads=5, moved_days=30), _row("quiet.com", 90)]
    events, links = signal_events(rows, NOW)
    assert (
        sorted((e.company.domain, e.type) for e in events)
        == [("a.com", "ad_engagement"), ("a.com", "high_intent_page_visit")]
        and links == {}
    )
    again, _ = signal_events(
        rows, NOW + timedelta(hours=20)
    )  # the same week: the same keys, so a rerun is counted once
    assert [e.event_id for e in events] == [e.event_id for e in again]
    later, _ = signal_events([_row("a.com", 90, ads=5)], NOW + timedelta(days=7))
    assert later[0].event_id not in {e.event_id for e in events}  # a new week is a new signal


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
