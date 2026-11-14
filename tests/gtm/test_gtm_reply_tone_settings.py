"""Settings → Outreach → Reply tone read: the switch, the status, the preview that stores nothing, and "Run it" that only queues."""
from __future__ import annotations

import pytest
from sqlalchemy import text

from gtm.modules.outreach import reply_tone, tone_settings
from gtm.platform.errors import Forbidden
from gtm.platform.types import utc_now_naive
from tests.gtm.test_gtm_outreach import admin_actor, rep_actor
from tests.gtm.test_gtm_reply_tone import FakeAi, outcome_id, outcome_of, reply_to, scene
from gtm.platform import ai


async def test_only_an_admin_switches_it_and_it_starts_off(db_session):
    rep, admin = await rep_actor(db_session), await admin_actor(db_session)
    now = utc_now_naive()
    first = await tone_settings.status(db_session, admin, now)
    assert first.on is False and first.can_edit is True and first.cap_per_hour == 200
    with pytest.raises(Forbidden):
        await tone_settings.switch(db_session, rep, True, now)
    assert (await tone_settings.switch(db_session, admin, True, now)).on is True
    assert (await tone_settings.status(db_session, rep, now)).can_edit is False


async def test_status_counts_waiting_replies(db_session):
    contact, enrollment = await scene(db_session)
    await reply_to(db_session, contact, enrollment, "Sounds good, call me", on=False)
    status = await tone_settings.status(db_session, await admin_actor(db_session), utc_now_naive())
    assert status.waiting == 1 and status.reads_24h == 0 and status.last_read_at is None


async def test_preview_reads_a_sample_and_stores_nothing(db_session, monkeypatch):
    contact, enrollment = await scene(db_session)
    await reply_to(db_session, contact, enrollment, "Yes, interested, let's talk", on=False)
    enrollment_id = enrollment.id
    fake = FakeAi()
    monkeypatch.setattr(ai, "claude_client", lambda: fake)
    result = await tone_settings.preview(db_session, await admin_actor(db_session), utc_now_naive())
    assert result.replies == 1 and result.read_now == 1 and result.samples[0].tone == "positive" and result.estimated_cost_usd >= 0
    assert await outcome_id(db_session, enrollment_id) is None
    assert await db_session.scalar(text("SELECT count(*) FROM ai_calls WHERE feature = 'outreach.reply_tone'")) == 0


async def test_run_it_only_queues_and_the_old_replies_then_get_read(db_session, monkeypatch):
    contact, enrollment = await scene(db_session)
    await reply_to(db_session, contact, enrollment, "Yes, interested, let's talk")
    await db_session.execute(text("UPDATE activities SET created_at = now() - interval '20 days' WHERE metadata->>'event_type' = 'reply_received'"))
    await db_session.commit()
    monkeypatch.setattr(ai, "claude_client", lambda: FakeAi())
    assert await reply_tone.run(db_session, utc_now_naive()) == 0  # on, but a 20-day-old reply waits for "Run it"
    queued = await tone_settings.run_backfill(db_session, await admin_actor(db_session), utc_now_naive())
    assert queued.backfill_queued is True and await outcome_of(db_session, enrollment) is None
    assert await reply_tone.run(db_session, utc_now_naive()) == 1
    assert await outcome_of(db_session, enrollment) == "positive"
