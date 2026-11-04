"""Migration 267 switches on Mark sent checked by Watchtower (Rakesh, 4 Nov), keeping every other LinkedIn sending setting."""
from __future__ import annotations

import importlib.util
from pathlib import Path

from sqlalchemy import text

from gtm.modules.linkedin_send import verify
from gtm.modules.outreach import page
from gtm.platform.types import utc_now_naive
from tests.gtm.test_gtm_outreach import rep_actor

_PATH = Path(__file__).resolve().parents[2] / "alembic" / "versions" / "267_verify_mark_sent_on.py"
_SPEC = importlib.util.spec_from_file_location("migration_267", _PATH)
migration = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(migration)  # type: ignore[union-attr]


async def _stored(session) -> dict:
    return (await session.execute(text("SELECT settings FROM linkedin_send_settings WHERE id = 1"))).scalar_one()


async def test_migration_267_left_it_on(db_session):
    assert await verify.is_on(db_session)


async def test_it_switches_on_and_keeps_the_other_settings(db_session):
    await db_session.execute(text("""INSERT INTO linkedin_send_settings (id, settings) VALUES (1, '{"daily_connects": 15, "verify_mark_sent": false}') ON CONFLICT (id) DO UPDATE SET settings = EXCLUDED.settings"""))
    await db_session.execute(migration.SWITCH_ON)
    assert await _stored(db_session) == {"daily_connects": 15, "verify_mark_sent": True}
    assert await verify.is_on(db_session)
    await db_session.execute(migration.SWITCH_OFF)
    assert await _stored(db_session) == {"daily_connects": 15}
    assert not await verify.is_on(db_session)


async def test_with_no_settings_yet_it_adds_only_the_switch(db_session):
    await db_session.execute(text("DELETE FROM linkedin_send_settings"))
    await db_session.execute(migration.SWITCH_ON)
    assert await _stored(db_session) == {"verify_mark_sent": True}


async def test_review_and_send_reports_it_on(db_session):
    rep = await rep_actor(db_session)
    await db_session.execute(migration.SWITCH_OFF)
    assert (await page.build(db_session, rep, None, None, utc_now_naive())).verify_mark_sent is False
    await db_session.execute(migration.SWITCH_ON)
    assert (await page.build(db_session, rep, None, None, utc_now_naive())).verify_mark_sent is True
