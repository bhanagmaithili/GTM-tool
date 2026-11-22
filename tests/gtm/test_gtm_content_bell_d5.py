"""D5: the bell on the new content flow. A TEST-titled piece on a new-flow channel rings the hand-over bell (we test in production on purpose); on an old-flow channel it stays silent. Marking a piece posted closes the publisher's alert at once. Read only: nothing is posted, sent or paid."""
from __future__ import annotations

from sqlalchemy import text

from tests.gtm.test_gtm_content_bell import _bells
from tests.gtm.test_gtm_content_pieces import _make, _marketer
from tests.gtm.test_gtm_content_plan_research import CHANNEL, switch_flow

TITLE = "[TEST] Dec 4 stub piece"


async def _world(api, db_session, *, flow):
    author, mine = await _marketer(db_session)
    approver, theirs = await _marketer(db_session, "marketing_head")
    await switch_flow(db_session, CHANNEL, flow)
    await db_session.flush()
    pid = (await _make(api, mine, approver_id=str(approver), title=TITLE, channel=CHANNEL))["id"]
    return author, mine, approver, theirs, pid


async def test_a_test_titled_piece_on_a_new_flow_channel_rings_each_hand_over_once_with_its_title(api, db_session):
    author, mine, approver, theirs, pid = await _world(api, db_session, flow=True)
    await api.post(f"/api/v2/content-pieces/{pid}/submit", headers=mine)
    assert [(r.type, r.title) for r in await _bells(db_session, approver)] == [("piece_to_review", f"{TITLE} is waiting for your approval")]
    assert await _bells(db_session, author) == []
    await api.post(f"/api/v2/content-pieces/{pid}/submit", headers=mine)  # a repeat call rings nobody twice
    assert len(await _bells(db_session, approver, open_only=False)) == 1
    await api.patch(f"/api/v2/content-pieces/{pid}", headers=mine, json={"body": "Edited text"})  # a re-save writes nothing new
    assert len(await _bells(db_session, approver, open_only=False)) == 1 and await _bells(db_session, author, open_only=False) == []
    await api.post(f"/api/v2/content-pieces/{pid}/approve", headers=theirs)
    assert await _bells(db_session, approver) == []  # approver's alert put away
    assert [(r.type, r.title) for r in await _bells(db_session, author)] == [("piece_approved_make_live", f"{TITLE} is approved, make it live")]  # no publish step: the owner makes it live


async def test_a_test_titled_piece_on_an_old_flow_channel_still_rings_nobody(api, db_session):
    author, mine, approver, theirs, pid = await _world(api, db_session, flow=False)
    await api.post(f"/api/v2/content-pieces/{pid}/submit", headers=mine)
    await api.post(f"/api/v2/content-pieces/{pid}/approve", headers=theirs)
    assert await _bells(db_session, approver, open_only=False) == [] and await _bells(db_session, author, open_only=False) == []


async def test_marking_a_piece_posted_closes_the_make_live_alert_at_once_without_a_sweep(api, db_session):
    author, mine, approver, theirs, pid = await _world(api, db_session, flow=True)
    await api.post(f"/api/v2/content-pieces/{pid}/submit", headers=mine)
    await api.post(f"/api/v2/content-pieces/{pid}/approve", headers=theirs)
    assert [r.type for r in await _bells(db_session, author)] == ["piece_approved_make_live"]
    done = await api.post(f"/api/v2/content-pieces/{pid}/mark-posted", headers=mine, json={"url": "https://beacon.li/blog/dec-4-stub"})
    assert done.status_code == 200, done.text
    assert (await db_session.execute(text("SELECT status FROM content_pieces WHERE id=:i"), {"i": pid})).scalar() == "posted"
    assert await _bells(db_session, author) == []  # no bell.sweep call here: the mark-posted hook closed it


async def test_no_link_mark_posted_closes_the_alert_at_once_and_a_repeat_changes_nothing(api, db_session):
    author, mine, approver, theirs, pid = await _world(api, db_session, flow=True)
    await api.post(f"/api/v2/content-pieces/{pid}/submit", headers=mine)
    await api.post(f"/api/v2/content-pieces/{pid}/approve", headers=theirs)
    assert [r.type for r in await _bells(db_session, author)] == ["piece_approved_make_live"] and await _bells(db_session, approver) == []
    done = await api.post(f"/api/v2/content-pieces/{pid}/mark-posted", headers=mine, json={"how": "no_link"})
    assert done.status_code == 200, done.text
    assert await _bells(db_session, author) == [] and await _bells(db_session, approver) == []  # closed with no producer call; nobody else is touched
    assert len(await _bells(db_session, author, open_only=False)) == 1  # the row is closed, not duplicated
    again = await api.post(f"/api/v2/content-pieces/{pid}/mark-posted", headers=mine, json={"how": "no_link"})
    assert again.status_code >= 400  # already posted: refused, nothing reopens
    assert await _bells(db_session, author) == [] and len(await _bells(db_session, author, open_only=False)) == 1
