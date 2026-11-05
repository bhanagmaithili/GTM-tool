"""A meeting from Rakesh's calendar never shows in another rep's ⌘K search (P0 privacy, 5 Nov). His calendar isn't synced for
the team (``unsynced_mailboxes``): what it brought in is for the people on it, even when it names an account's own people. The
search reads meetings through ``privacy.meetings_seen`` like everything else; there is no second privacy path."""
from __future__ import annotations

import json
from datetime import timedelta
from types import SimpleNamespace

from sqlalchemy import text

from app.api.v1.endpoints import global_search as search
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import insert_row, make_account, make_deal, make_prospect, make_user


async def _meeting(db, account, deal, title: str, attendees: list[str], *, ago: int = 0, **columns):
    now = utc_now_naive() - timedelta(minutes=ago)
    return await insert_row(
        db, "meetings", title=title, attendees=[{"email": email} for email in attendees], scheduled_at=now, company_id=account, deal_id=deal, status="scheduled",
        meeting_type="discovery", manually_linked=False, created_at=now, updated_at=now, **columns,
    )  # fmt: skip


async def _found(db, user, q: str) -> list[str]:
    response = await search.global_search(session=db, current_user=SimpleNamespace(id=user, role="admin", is_admin=True), q=q)
    return [item.title for section in response.sections if section.key == "meetings" for item in section.items]


async def test_a_meeting_from_rakesh_calendar_never_shows_in_another_reps_search(db_session):
    ae = await make_user(db_session, role="ae", email="ae@beacon.test")
    other = await make_user(db_session, role="sdr", email="other@beacon.test")
    rakesh = await make_user(db_session, role="admin", email="rakesh@beacon.test")
    await db_session.execute(text("UPDATE unsynced_mailboxes SET user_ids = CAST(:ids AS jsonb) WHERE id = 1"), {"ids": json.dumps([str(rakesh)])})
    account = await make_account(db_session, name="Corelight", domain="corelight.example", assigned_to_id=ae)
    await make_prospect(db_session, account, first_name="Dana", email="dana@corelight.example", assigned_to_id=ae)
    deal = await make_deal(db_session, account, name="Corelight - Beacon", assigned_to_id=ae)
    # On Rakesh's calendar, with the account's own people: still not for the team.
    await _meeting(db_session, account, deal, "Corelight board prep", ["dana@corelight.example", "rakesh@beacon.test"], owner_user_id=rakesh, synced_by_user_id=rakesh, external_source="google_calendar")
    await _meeting(db_session, account, deal, "Corelight demo", ["dana@corelight.example"], ago=5)
    await db_session.commit()

    for rep in (ae, other):
        found = await _found(db_session, rep, "Corelight")
        assert "Corelight board prep" not in found
        assert "Corelight demo" in found  # the account's own meetings still are
    assert "Corelight board prep" in await _found(db_session, rakesh, "Corelight")  # he is on it
