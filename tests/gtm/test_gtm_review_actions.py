"""The weekly review meeting's action items: read from the notes, suggested to a leader, a task on My Day only when approved."""
from __future__ import annotations

import uuid
from datetime import timedelta

from sqlalchemy import text

from gtm.modules.salesreview import actions
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, insert_row, make_user, token_for

NOTES = """Summary
The team reviewed the pipeline.

Suggested next steps
* [Ada Rep] Send the revised pricing to Acme by Friday.
* [Bo] Book the POC kickoff with Globex.
- Nobody in particular should refresh the forecast sheet.

Details
Something else with a * bullet.
* [Ada Rep] Not an action: this is under Details.
"""
BASE = "/api/v2/sales-review"


async def note(session, owner, subject="Notes: Weekly sales review", hours_ago=2, text_="", **columns):
    return await insert_row(
        session, "meeting_notes", user_id=owner, provider="gemini", message_id=f"<{uuid.uuid4()}@x>", subject=subject, sender="gemini-notes@google.com", received_at=utc_now_naive() - timedelta(hours=hours_ago),
        text=text_ or NOTES, created_at=utc_now_naive(), **columns,
    )


def test_the_next_steps_are_read_with_who_they_are_for_and_nothing_else():
    found = actions.extract(NOTES)
    assert found == [("Ada Rep", "Send the revised pricing to Acme by Friday."), ("Bo", "Book the POC kickoff with Globex."), (None, "Nobody in particular should refresh the forecast sheet.")]
    assert actions.extract("No steps here at all") == [] and actions.extract(None) == []


async def _people(db):
    head = await make_user(db, role="sales_head", name="John")
    ada = await make_user(db, role="ae", name="Ada Rep")
    bo = await make_user(db, role="ae", name="Bo Lee")
    return head, ada, bo


async def test_only_leaders_open_the_review_and_reps_see_nothing(api, db_session):
    head, ada, _ = await _people(db_session)
    await db_session.commit()
    for path in ("/notes/recent",):
        assert (await api.get(f"{BASE}{path}", headers=bearer(token_for(ada, "ae")))).status_code == 403
        assert (await api.get(f"{BASE}{path}", headers=bearer(token_for(head, "sales_head")))).status_code == 200
    assert (await api.post(f"{BASE}/sessions", json={"pasted": NOTES}, headers=bearer(token_for(ada, "ae")))).status_code == 403


async def test_the_picker_lists_only_calls_the_reviewer_was_in_the_review_first_and_unknown_guests_last(api, db_session):
    head, ada, _ = await _people(db_session)
    await note(db_session, head, subject="Notes: Acme demo", hours_ago=5)
    await note(db_session, head, subject="Notes: Weekly sales review", hours_ago=3)
    await note(db_session, ada, subject="Notes: Weekly sales review", hours_ago=2)  # the same call in Ada's mailbox: shown once
    await note(db_session, ada, subject="Notes: Ada's one to one with Bo", hours_ago=2)  # not John's call, guests unknown
    await note(db_session, head, subject="Notes: Old one", hours_ago=24 * 20)
    await db_session.commit()
    rows = (await api.get(f"{BASE}/notes/recent", headers=bearer(token_for(head, "sales_head")))).json()
    assert [(r["title"], r["group"]) for r in rows] == [("Weekly sales review", "likely"), ("Acme demo", "other"), ("Ada's one to one with Bo", "unsure")]


async def test_a_picked_call_can_be_remembered_so_the_same_title_is_first_next_week_and_can_be_forgotten(api, db_session):
    head, *_ = await _people(db_session)
    chosen = await note(db_session, head, subject="Notes: Tuesday pipeline huddle", hours_ago=30)
    await note(db_session, head, subject="Notes: Acme demo", hours_ago=2)
    await db_session.commit()
    who = bearer(token_for(head, "sales_head"))
    assert (await api.put(f"{BASE}/notes/usual", json={"note_id": str(chosen)}, headers=who)).json() == {"usual": True}
    later = await note(db_session, head, subject="Notes: Tuesday pipeline huddle", hours_ago=1)
    await db_session.commit()
    rows = (await api.get(f"{BASE}/notes/recent", headers=who)).json()
    assert rows[0]["id"] == str(later) and rows[0]["group"] == "usual"
    assert (await api.put(f"{BASE}/notes/usual", json={"note_id": None}, headers=who)).json() == {"usual": False}
    assert (await api.get(f"{BASE}/notes/recent", headers=who)).json()[0]["group"] == "likely"


async def test_an_action_item_typed_in_is_approved_at_once_with_an_owner_and_waits_without_one_and_past_reviews_list_it(api, db_session):
    head, ada, _ = await _people(db_session)
    await db_session.commit()
    who = bearer(token_for(head, "sales_head"))
    made = (await api.post(f"{BASE}/sessions", json={"blank": True}, headers=who)).json()
    assert made["items"] == [] and made["source"] == "hand"
    assert (await api.post(f"{BASE}/sessions", json={"blank": True}, headers=who)).json()["id"] == made["id"]  # this week's review, reopened
    mine = await api.post(f"{BASE}/sessions/{made['id']}/items", json={"text": "Call Acme's CFO", "owner_user_id": str(ada), "due_on": "2026-11-20"}, headers=who)
    assert mine.status_code == 200 and mine.json()["status"] == "approved" and mine.json()["added_by_hand"] is True
    row = (await db_session.execute(text("SELECT assigned_to_id, due_at FROM tasks WHERE source = 'sales_review'"))).one()
    assert row.assigned_to_id == ada and row.due_at.date().isoformat() == "2026-11-20"
    assert await db_session.scalar(text("SELECT count(*) FROM notifications WHERE user_id = :u AND type = 'review_action'"), {"u": ada}) == 1
    loose = (await api.post(f"{BASE}/sessions/{made['id']}/items", json={"text": "Think about pricing"}, headers=who)).json()
    assert loose["status"] == "suggested" and loose["owner_user_id"] is None
    assert await db_session.scalar(text("SELECT count(*) FROM tasks WHERE source = 'sales_review'")) == 1  # nothing sent for the one with no owner
    assert (await api.post(f"{BASE}/sessions/{made['id']}/items", json={"text": "  "}, headers=who)).status_code == 422
    past = (await api.get(f"{BASE}/reviews/past", headers=who)).json()
    assert [(p["id"], p["items"], p["approved"], p["done"]) for p in past] == [(made["id"], 2, 1, 0)]
    assert (await api.get(f"{BASE}/reviews/past", headers=bearer(token_for(ada, "ae")))).status_code == 403


async def test_nothing_reaches_a_rep_until_a_leader_approves_and_then_one_task_and_one_bell(api, db_session):
    head, ada, bo = await _people(db_session)
    saved = await note(db_session, head)
    await db_session.commit()
    who = bearer(token_for(head, "sales_head"))
    made = (await api.post(f"{BASE}/sessions", json={"note_id": str(saved)}, headers=who)).json()
    assert [i["status"] for i in made["items"]] == ["suggested"] * 3
    assert made["items"][0]["owner_user_id"] == str(ada) and made["items"][2]["owner_user_id"] is None
    assert await db_session.scalar(text("SELECT count(*) FROM tasks WHERE source = 'sales_review'")) == 0
    again = (await api.post(f"{BASE}/sessions", json={"note_id": str(saved)}, headers=who)).json()
    assert again["id"] == made["id"] and len(again["items"]) == 3

    first, second, third = made["items"]
    approved = await api.put(f"{BASE}/items/{first['id']}", json={"status": "approved"}, headers=who)
    assert approved.status_code == 200 and approved.json()["status"] == "approved"
    row = (await db_session.execute(text("SELECT assigned_to_id, status FROM tasks WHERE source = 'sales_review'"))).one()
    assert row.assigned_to_id == ada and row.status == "open"
    assert await db_session.scalar(text("SELECT count(*) FROM notifications WHERE user_id = :u AND type = 'review_action'"), {"u": ada}) == 1
    assert (await api.put(f"{BASE}/items/{first['id']}", json={"status": "approved"}, headers=who)).status_code == 422  # once

    assert (await api.put(f"{BASE}/items/{third['id']}", json={"status": "approved"}, headers=who)).status_code == 422  # nobody named
    owned = await api.put(f"{BASE}/items/{third['id']}", json={"status": "approved", "owner_user_id": str(bo), "text": "Refresh the forecast sheet"}, headers=who)
    assert owned.json()["text"] == "Refresh the forecast sheet"
    denied = await api.put(f"{BASE}/items/{second['id']}", json={"status": "denied"}, headers=who)
    assert denied.json()["status"] == "denied"
    assert await db_session.scalar(text("SELECT count(*) FROM tasks WHERE source = 'sales_review'")) == 2


async def test_pasted_notes_are_read_and_not_kept(api, db_session):
    head, *_ = await _people(db_session)
    await db_session.commit()
    made = (await api.post(f"{BASE}/sessions", json={"pasted": NOTES, "title": "Review 13 Nov"}, headers=bearer(token_for(head, "sales_head")))).json()
    assert made["title"] == "Review 13 Nov" and len(made["items"]) == 3
    assert (await api.post(f"{BASE}/sessions", json={}, headers=bearer(token_for(head, "sales_head")))).status_code == 422
