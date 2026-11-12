"""Apollo's cost is shown per account from what runs really spent, and a day's spend past the alert level is told once (11 Nov: planned 186, spent about 472)."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from gtm.modules.enrichment import providers, spend
from gtm.modules.enrichment.models import EnrichmentSettingsRecord
from gtm.modules.notifications import settings as notification_settings
from gtm.modules.notifications.models import NotificationSendRecord
from gtm.modules.sourcing.models import StudioRunRecord

pytestmark = pytest.mark.asyncio
NOW = datetime(2026, 11, 11, 12, 0)


def run(accounts: int) -> StudioRunRecord:
    return StudioRunRecord(id=uuid.uuid4(), job_slot="prospecting", workflow_id="wf", status="succeeded", section="sales", is_test=False, queued_at=NOW, started_at=NOW, ended_at=NOW, counts={}, skipped=[], request={"mode": "batch", "company_ids": [str(uuid.uuid4()) for _ in range(accounts)]})


def spent(session, credits: int, *, run_id=None, when=NOW - timedelta(hours=1)) -> None:
    providers.record(session, "apollo", "phone", uuid.uuid4(), "found", when, run_id=run_id, credits=credits, estimated=False)


async def test_the_per_account_estimate_is_what_recent_runs_really_spent_per_account_and_the_worst_is_a_full_target(db_session):
    assert await spend.per_account(db_session, NOW) == (spend.FALLBACK_TYPICAL, 48)
    first, second = run(1), run(3)
    db_session.add_all([first, second])
    await db_session.flush()
    for credits in (5, 5, 5, 5):  # 20 credits on the single-account run
        spent(db_session, credits, run_id=first.id)
    for credits in (5, 5, 5):  # 15 on the three-account run: 5 an account
        spent(db_session, credits, run_id=second.id)
    await db_session.commit()
    typical, worst = await spend.per_account(db_session, NOW)
    assert typical == round(35 / 4) and worst == 48  # 8 people x (1 email + 5 phone)


async def test_a_days_spend_past_the_alert_level_is_told_once_and_below_it_nobody(db_session):
    settings = await notification_settings.load(db_session)
    settings.sales_reviewers = ["annie@beacon.li"]
    await providers.save_settings(db_session, providers.DEFAULT_ORDER, 10, 1000, ["john@beacon.li"], None, NOW)
    for _ in range(100):
        spent(db_session, 5)  # 500 credits: under 600
    await db_session.commit()
    assert await spend.check(db_session, NOW) == 0
    spent(db_session, 5)
    spent(db_session, 5, when=NOW - timedelta(days=2))  # too old to count
    await db_session.commit()
    assert await spend.check(db_session, NOW) == 0  # 505: still under
    for _ in range(20):
        spent(db_session, 5)
    await db_session.commit()
    assert await spend.check(db_session, NOW) >= 1 and await spend.check(db_session, NOW) == 0  # 605 in 24 h: told once
    sent = list((await db_session.scalars(select(NotificationSendRecord).where(NotificationSendRecord.dedupe_key.like("provider:spend:%")))).all())
    assert sent and "605 credits" in (sent[0].subject + sent[0].body)
    # An admin's own level (kept in the settings row) is honoured.
    row = await db_session.get(EnrichmentSettingsRecord, 1)
    row.blocked = {**(row.blocked or {}), spend.ALERT_KEY: 5000}
    assert await spend.daily_alert_level(db_session) == 5000


async def test_the_settings_api_shows_the_alert_level_and_the_last_24_hours_and_keeps_the_level_when_a_save_leaves_it_out(db_session):
    from gtm.modules.enrichment import api

    spent(db_session, 5, when=datetime.utcnow() - timedelta(hours=1))  # the view counts the last 24 hours from the real clock
    await db_session.commit()
    view = await api._view(db_session)
    assert (view.apollo_daily_alert, view.apollo_credits_24h) == (600, 5)
    await providers.save_settings(db_session, providers.DEFAULT_ORDER, 10, 1000, [], None, NOW, apollo_daily_alert=900)
    await providers.save_settings(db_session, providers.DEFAULT_ORDER, 10, 1000, ["x@beacon.li"], None, NOW)  # a save that leaves it out
    assert (await api._view(db_session)).apollo_daily_alert == 900
    with pytest.raises(Exception, match="at least 1"):
        await providers.save_settings(db_session, providers.DEFAULT_ORDER, 10, 1000, [], None, NOW, apollo_daily_alert=0)
