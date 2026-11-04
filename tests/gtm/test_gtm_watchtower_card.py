"""The Watchtower card in Settings → Connections (spec 42.1, 42.4 and 42.5).

Anyone sees how their own Watchtower is doing, from what it last told the server, and downloads it from the link an admin set.
No link is built in. An admin's link, version and what's new show who saved them, and a download that didn't start tells admins once.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

import pytest
from sqlalchemy import text

from gtm.modules.linkedin_send import api as linkedin_send_api, card, settings as send_settings
from gtm.modules.watchtower.models import SalesNavPersonRecord
from tests.gtm.factories import bearer, make_user, token_for

# A Tuesday, 1 pm in New York.
NOW = datetime(2026, 11, 3, 18, 0)
LINK = "https://drive.google.com/file/d/1AbC_watchtower-034/view?usp=sharing"
LIMITS = {"enabled": True, "daily_connect_cap": 15, "weekly_connect_cap": 70, "daily_message_cap": 30, "min_delay_s": 45, "max_delay_s": 120, "hours_start": "08:00", "hours_end": "18:00", "pending_invite_cap": 400, "min_version": "0.3.4"}


async def _workspace(session, **settings) -> None:
    row = await send_settings.row_of(session)
    row.settings = {**LIMITS, **settings}
    await session.flush()


async def _rep(session, client: str | None = "watchtower/0.3.4", *, ago: timedelta | None = timedelta(minutes=2), role: str = "sdr", **columns) -> uuid.UUID:
    user = await make_user(session, role=role, name="Jacob David Raudy")
    rep = await send_settings.rep_of(session, user)
    rep.enabled, rep.timezone_set, rep.last_client, rep.last_poll_at = True, "America/New_York", client, NOW - ago if ago else None
    for key, value in columns.items():
        setattr(rep, key, value)
    await session.flush()
    return user


async def _state(session, user) -> tuple[str, str | None]:
    shown = await card.card_for(session, user, NOW)
    return shown.state, shown.off_reason


async def test_the_card_says_how_watchtower_is_doing_from_its_last_check_in(db_session):
    await _workspace(db_session)
    running = await _rep(db_session)
    shown = await card.card_for(db_session, running, NOW)
    assert (shown.state, shown.version, shown.hours, shown.connects_today, shown.connect_cap) == ("running", "0.3.4", "8 am to 6 pm US Eastern", 0, 15)
    assert shown.download_url is None  # No link is built in.
    assert await _state(db_session, await _rep(db_session, None, ago=None)) == ("not_installed", None)
    assert await _state(db_session, await _rep(db_session, "watchtower/0.3.0")) == ("update_needed", None)
    assert await _state(db_session, await _rep(db_session, ago=timedelta(minutes=40))) == ("not_running", None)
    assert await _state(db_session, await _rep(db_session, mode="off")) == ("off", card.OFF_IN_WATCHTOWER)
    assert await _state(db_session, await _rep(db_session, enabled=False)) == ("off", card.OFF_FOR_YOU)
    late = await _rep(db_session, ago=timedelta(hours=3))
    assert (await card.card_for(db_session, late, NOW + timedelta(hours=8))).state == "resting"  # 9 pm there: it's not expected to check in.
    await _workspace(db_session, enabled=False)
    assert await _state(db_session, running) == ("off", card.OFF_FOR_EVERYONE)


async def test_sales_navigator_check_ins_count_and_get_their_own_line(db_session):
    await _workspace(db_session)
    user = await make_user(db_session, role="ae", name="Pravalika")
    db_session.add(SalesNavPersonRecord(user_id=user, enabled=True, saves_enabled=False, last_client="watchtower/0.3.4", last_sync_at=NOW - timedelta(hours=4), calibration_at=NOW - timedelta(days=1), updated_at=NOW - timedelta(minutes=3)))
    await db_session.flush()
    shown = await card.card_for(db_session, user, NOW)
    assert (shown.version, shown.salesnav.calibrated, shown.salesnav.saves_on) == ("0.3.4", True, False)
    assert shown.state == "off"  # Checked in, but LinkedIn sending isn't on for them yet.


async def test_an_admin_sets_where_reps_download_and_every_rep_sees_it(db_session, api, monkeypatch):
    # The rep checked in 2 minutes before NOW; the endpoint reads the clock, so it's NOW there too, whatever the hour.
    monkeypatch.setattr(linkedin_send_api, "utc_now_naive", lambda: NOW)
    admin, sdr = await make_user(db_session, role="admin", name="Annie"), await _rep(db_session, "watchtower/0.3.3", role="sdr")
    await _workspace(db_session, min_version="0.3.3")
    await db_session.commit()
    body = {**LIMITS, "min_version": "0.3.3", "download_link": "https://example.com/watchtower.zip", "download_version": "0.3.4", "download_notes": "Creates the Beacon Watch list."}
    refused = await api.put("/api/v2/linkedin-send/settings", json=body, headers=bearer(token_for(admin, "admin")))
    assert refused.status_code == 422 and "Google Drive" in refused.json()["detail"]
    saved = (await api.put("/api/v2/linkedin-send/settings", json={**body, "download_link": LINK}, headers=bearer(token_for(admin, "admin")))).json()
    assert saved["download_url"] == "https://drive.google.com/uc?export=download&id=1AbC_watchtower-034" and saved["download_saved_by"]["name"] == "Annie"
    shown = await api.get("/api/v2/linkedin-send/card", headers=bearer(token_for(sdr, "sdr")))
    assert shown.status_code == 200
    seen = shown.json()
    assert (seen["state"], seen["latest_version"], seen["update_available"], seen["whats_new"]) == ("running", "0.3.4", True, "Creates the Beacon Watch list.")
    assert seen["download_url"] == saved["download_url"]
    # Saving the same link again doesn't change who saved it.
    later = (await api.put("/api/v2/linkedin-send/settings", json={**body, "download_link": LINK, "daily_connect_cap": 12}, headers=bearer(token_for(admin, "admin")))).json()
    assert later["download_saved_at"] == saved["download_saved_at"]


async def test_a_download_that_didnt_start_tells_each_admin_once_per_file(db_session):
    first, second = await make_user(db_session, role="admin", name="Annie"), await make_user(db_session, role="superadmin", name="Rakesh")
    rep = await _rep(db_session)
    await _workspace(db_session)
    assert await card.download_trouble(db_session, rep, NOW) == 0  # No link: nothing to share.
    await _workspace(db_session, download_link=LINK)
    assert await card.download_trouble(db_session, rep, NOW) == 2
    assert await card.download_trouble(db_session, rep, NOW) == 0
    titles = (await db_session.execute(text("SELECT user_id FROM notifications WHERE type = :t"), {"t": card.TROUBLE})).scalars().all()
    assert sorted(titles) == sorted([first, second])


@pytest.mark.parametrize(("start", "end", "said"), [("08:00", "18:00", "8 am to 6 pm"), ("08:30", "12:00", "8:30 am to 12 pm"), ("00:00", "17:15", "12 am to 5:15 pm")])
def test_hours_read_like_a_clock(start, end, said):
    assert card.hours_of({"hours_start": start, "hours_end": end}, None).startswith(said)
