"""Marketing's bell kinds: written when a step starts, put away when it moves on, never duplicated, Marketing people only."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import text

from gtm.modules.content import bell
from gtm.modules.content.models import ContentPieceRecord as Piece
from tests.gtm.factories import bearer, insert_row, make_user, token_for
from tests.gtm.test_gtm_content_pieces import _make, _marketer

KINDS = (bell.TO_REVIEW, bell.SENT_BACK, bell.MAKE_LIVE, bell.THEME)


async def _bells(db, user, open_only=True):
    rows = (await db.execute(text("SELECT type, title, action_payload, workspace, dismissed_at FROM notifications WHERE user_id=:u AND type = ANY(:k) ORDER BY created_at"), {"u": user, "k": list(KINDS)})).all()
    return [r for r in rows if not open_only or r.dismissed_at is None]


async def _task(db, **cols):
    tid = uuid.uuid4()
    now = datetime.now(UTC).replace(tzinfo=None)
    return await insert_row(db, "tasks", id=tid, entity_id=tid, created_at=now, updated_at=now, **cols)


async def _inbox(api, headers):
    return (await api.get("/api/v2/inbox?box=action", headers=headers)).json()["items"]


async def test_each_piece_kind_is_written_once_for_the_right_person_and_opens_the_piece(api, db_session):
    author, mine = await _marketer(db_session)
    approver, theirs = await _marketer(db_session, "marketing_head")
    pid = (await _make(api, mine, approver_id=str(approver), title="Encore launch post"))["id"]
    await api.post(f"/api/v2/content-pieces/{pid}/submit", headers=mine)
    got = await _bells(db_session, approver)
    assert [(r.type, r.title, r.workspace, r.action_payload) for r in got] == [("piece_to_review", "Encore launch post is waiting for your approval", "marketing", {"piece_id": pid})]
    assert await _bells(db_session, author) == []
    items = await _inbox(api, theirs)
    assert [(i["kind"], i["link"]) for i in items] == [("piece_to_review", f"/marketing/pieces?tab=review&piece={pid}")]

    await api.post(f"/api/v2/content-pieces/{pid}/send-back", headers=theirs, json={"body": "Add the booth number.\nFix the date."})
    assert await _bells(db_session, approver) == []  # moved on: cleared
    back = await _bells(db_session, author)
    assert [(r.type, r.title) for r in back] == [("piece_sent_back", "Your Encore launch post was sent back (2 changes)")]
    assert (await _inbox(api, mine))[0]["link"] == f"/marketing/pieces?tab=review&piece={pid}"

    await api.post(f"/api/v2/content-pieces/{pid}/submit", headers=mine)  # again: sent-back alert cleared, approver asked again (the same row reopens)
    assert await _bells(db_session, author) == []
    assert [r.type for r in await _bells(db_session, approver)] == ["piece_to_review"]
    await api.post(f"/api/v2/content-pieces/{pid}/submit", headers=mine)  # a repeat call changes nothing
    assert len(await _bells(db_session, approver, open_only=False)) == 1

    await api.post(f"/api/v2/content-pieces/{pid}/approve", headers=theirs)
    assert await _bells(db_session, approver) == []
    live = await _bells(db_session, author)  # no make-live step: the owner (author) makes it live
    assert [(r.type, r.title, r.action_payload) for r in live] == [("piece_approved_make_live", "Encore launch post is approved, make it live", {"piece_id": pid})]
    assert (await _inbox(api, mine))[0]["link"] == f"/marketing/pieces?tab=ready&piece={pid}"

    await db_session.execute(text("UPDATE content_pieces SET status='posted' WHERE id=:i"), {"i": pid})
    await bell.sweep(db_session)  # lazy clear once the piece moved on
    assert await _bells(db_session, author) == []


async def test_a_test_piece_never_notifies_and_sales_and_partners_never_receive_these_kinds(api, db_session):
    author, mine = await _marketer(db_session)
    approver, theirs = await _marketer(db_session, "marketing_head")
    pid = (await _make(api, mine, approver_id=str(approver), title="[TEST] launch"))["id"]
    await api.post(f"/api/v2/content-pieces/{pid}/submit", headers=mine)
    assert await _bells(db_session, approver) == []
    # A Sales rep and a partner user named as the approver or owner of a piece get nothing.
    for role in ("ae", "sdr", "partner_manager"):
        other = await make_user(db_session, role=role)
        piece = Piece(id=uuid.uuid4(), kind="post", title="Real post", body="b", status="in_review", author_id=other, owner_id=other, approver_id=other)
        db_session.add(piece)
        await db_session.flush()
        await bell.notify_to_review(db_session, piece)
        await bell.notify_sent_back(db_session, piece, 1)
        await bell.notify_approved_make_live(db_session, piece)
        task = await _task(db_session, entity_type="marketing", task_type="manual", title="t", status="open", workspace="marketing", assigned_to_id=other)
        await bell.notify_theme_needed(db_session, type("T", (), {"id": task, "assigned_to_id": other, "channel": "Newsletter"})())
        assert await _bells(db_session, other, open_only=False) == []
        assert (await api.get("/api/v2/inbox/counts", headers=bearer(token_for(other, role)))).json()["action"] == 0


async def test_the_theme_alert_names_the_channel_opens_the_task_and_clears_when_the_task_closes(api, db_session):
    person, mine = await _marketer(db_session)
    task = await _task(db_session, entity_type="marketing", task_type="manual", title="Give the theme", status="open", workspace="marketing", assigned_to_id=person)
    fake = type("T", (), {"id": task, "assigned_to_id": person, "channel": "Newsletter"})()
    await bell.notify_theme_needed(db_session, fake)
    await bell.notify_theme_needed(db_session, fake)  # a re-trigger: still one
    got = await _bells(db_session, person, open_only=False)
    assert [(r.type, r.title, r.action_payload) for r in got] == [("theme_needed", "Choose the theme: Newsletter", {"task_id": str(task)})]
    assert (await _inbox(api, mine))[0]["link"] == f"/marketing/my-day?task={task}"
    await db_session.execute(text("UPDATE tasks SET status='completed' WHERE id=:i"), {"i": task})
    await bell.sweep(db_session)
    assert await _bells(db_session, person) == []


async def test_sales_inbox_counts_are_unchanged_by_the_marketing_kinds(api, db_session):
    rep = await make_user(db_session, role="ae")
    await insert_row(db_session, "notifications", user_id=rep, type="next_step_due", title="Next step", workspace="sales")
    assert (await api.get("/api/v2/inbox/counts", headers=bearer(token_for(rep, "ae")))).json() == {"action": 1, "updates": 0, "snoozed": 0, "expired": 0, "other_workspace": 0}
    marketer, _ = await _marketer(db_session)
    piece = Piece(id=uuid.uuid4(), kind="post", title="Real post", body="b", status="in_review", author_id=marketer, owner_id=marketer, approver_id=marketer)
    db_session.add(piece)
    await db_session.flush()
    await bell.notify_to_review(db_session, piece)
    assert (await api.get("/api/v2/inbox/counts", headers=bearer(token_for(rep, "ae")))).json()["action"] == 1
