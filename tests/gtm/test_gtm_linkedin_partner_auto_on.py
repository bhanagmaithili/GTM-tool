"""A partnerships rep's Watchtower is switched on at their first connection (Rakesh, 13 Nov 2026), once: an admin who turns them off stays obeyed."""
from __future__ import annotations

import pytest
from sqlalchemy import text

from gtm.modules.linkedin_send import settings as send_settings, views
from tests.gtm.factories import make_user
from tests.gtm.test_gtm_linkedin_send import WORKING

pytestmark = pytest.mark.asyncio


async def _partnerships(session, user_id) -> None:
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'partner_workspace', true)"), {"id": user_id})


async def test_a_partnerships_rep_is_switched_on_auto_at_first_connection_and_the_zone_is_kept(db_session):
    rep = await make_user(db_session, role="ae")
    await _partnerships(db_session, rep)
    await views.config_for(db_session, rep, "Asia/Kolkata", "watchtower/0.4.10", WORKING)
    row = await send_settings.rep_of(db_session, rep)
    assert (row.enabled, row.mode, row.timezone, row.last_poll_at is not None) == (True, "auto", "Asia/Kolkata", True)


async def test_an_admin_who_turns_them_off_after_the_first_connection_stays_obeyed(db_session):
    rep = await make_user(db_session, role="ae")
    await _partnerships(db_session, rep)
    await views.config_for(db_session, rep, None, "watchtower/0.4.10", WORKING)
    await views.save_rep(db_session, rep, False, None, WORKING)
    await views.config_for(db_session, rep, None, "watchtower/0.4.10", WORKING)
    assert (await send_settings.rep_of(db_session, rep)).enabled is False


async def test_a_sales_rep_is_never_switched_on_by_connecting(db_session):
    rep = await make_user(db_session, role="ae")
    await views.config_for(db_session, rep, None, "watchtower/0.4.10", WORKING)
    assert (await send_settings.rep_of(db_session, rep)).enabled is False
