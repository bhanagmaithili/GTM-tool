"""The ⌘K search finds the best meetings the viewer may see by picking candidates first, then checking privacy on those alone
(P0, 5 Nov: 8 to 15 seconds, the privacy check's contacts scan run on every meeting the words matched). Same meetings, same order."""
from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace

from sqlalchemy import text

from app.api.v1.endpoints import global_search as search
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import insert_row, make_account, make_deal, make_prospect, make_user


async def _scene(db):
    ae = await make_user(db, role="ae", email="ae@beacon.test")
    other = await make_user(db, role="ae", email="other@beacon.test")
    account = await make_account(db, name="Corelight", domain="corelight.example", assigned_to_id=ae)
    await make_prospect(db, account, first_name="Dana", email="dana@corelight.example", assigned_to_id=ae)
    deal = await make_deal(db, account, name="Corelight - Beacon", assigned_to_id=ae)
    return ae, other, account, deal


async def _meeting(db, account, deal, title: str, attendees: list[str], *, ago: int = 0, owner=None):
    now = utc_now_naive() - timedelta(minutes=ago)
    return await insert_row(
        db, "meetings", title=title, attendees=[{"email": email} for email in attendees], scheduled_at=now, company_id=account, deal_id=deal, status="scheduled",
        meeting_type="discovery", manually_linked=False, created_at=now, updated_at=now, owner_user_id=owner,
    )  # fmt: skip


async def _found(db, user, q: str) -> list[str]:
    response = await search.global_search(session=db, current_user=SimpleNamespace(id=user, role="admin", is_admin=True), q=q)
    return [item.title for section in response.sections if section.key == "meetings" for item in section.items]


async def test_meetings_search_shows_the_clearly_mapped_and_the_viewers_own_and_hides_the_rest(db_session):
    ae, other, account, deal = await _scene(db_session)
    await _meeting(db_session, account, deal, "Corelight demo", ["dana@corelight.example"], ago=1)
    await _meeting(db_session, account, deal, "Corelight comp chat", ["a@beacon.test", "b@beacon.test"], ago=2, owner=ae)
    await _meeting(db_session, account, deal, "Corelight investor call", ["partner@vc.example", "x@beacon.test"], ago=3)
    await db_session.commit()

    assert set(await _found(db_session, ae, "Corelight")) == {"Corelight demo", "Corelight comp chat"}
    assert "Corelight investor call" not in await _found(db_session, other, "Corelight")
    assert "Corelight comp chat" not in await _found(db_session, other, "Corelight")
    assert "Corelight demo" in await _found(db_session, other, "Corelight")  # clearly the account's: shared


async def test_a_page_of_meetings_the_viewer_may_not_see_doesnt_hide_the_ones_after_it(db_session, monkeypatch):
    ae, other, account, deal = await _scene(db_session)
    monkeypatch.setattr(search, "MEETING_PAGE", 3)
    for index in range(5):  # newest and best matches first, all private to someone else
        await _meeting(db_session, account, deal, f"Corelight private {index}", ["partner@vc.example", "x@beacon.test"], ago=index)
    await _meeting(db_session, account, deal, "Corelight demo", ["dana@corelight.example"], ago=60)
    await db_session.commit()

    assert await _found(db_session, other, "Corelight") == ["Corelight demo"]
    assert (await db_session.execute(text("SELECT count(*) FROM meetings"))).scalar_one() == 6

