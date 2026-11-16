"""Ask 4: channel rhythms, and the park gate on recurring items (a parked channel makes no new recurring item; a restart makes it again)."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import text

from gtm.modules.tasks.recurrence import next_due
from tests.gtm.test_gtm_marketing_control import _person
from tests.gtm.test_gtm_marketing_control_edit import BASE, _plan


def test_rhythms_follow_the_previous_due_date():
    due = datetime(2026, 11, 20, 9)
    assert next_due(due, "weekly", datetime(2026, 12, 5)) == due + timedelta(days=7)
    assert next_due(due, "fortnightly", datetime(2026, 12, 5)) == due + timedelta(days=14)
    assert next_due(due, "twice_weekly", datetime(2026, 12, 5)) == due + timedelta(days=3)
    assert next_due(due, "three_weekly", datetime(2026, 12, 5)) == due + timedelta(days=2)
    assert next_due(datetime(2026, 1, 31), "monthly", datetime(2026, 2, 1)) == datetime(2026, 2, 28)



async def test_parking_stops_the_next_recurring_item_and_a_restart_makes_it_again(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    harika, _ = await _person(db_session, "marketing", name="Harika")
    cid = await _plan(db_session, harika)
    url = f"{BASE}/motions/be-found/items"
    due = (datetime.utcnow() + timedelta(days=1)).isoformat() + "Z"
    assert (await api.post(url, json={"title": "Creators check-in", "channel": "Blog articles", "owner_id": str(harika), "due_at": due, "recurrence": "bogus"}, headers=ceo)).status_code == 422
    made = (await api.post(url, json={"title": "Creators check-in", "channel": "Blog articles", "owner_id": str(harika), "due_at": due, "recurrence": "fortnightly"}, headers=ceo)).json()["item"]
    assert made["recurrence"] == "fortnightly" and made["recurrence_label"] == "Every fortnight"

    from gtm.modules.tasks import flow

    # Park the channel, then finish the item: no next one is made.
    assert (await api.put(f"{BASE}/channels/{cid}/state", json={"state": "parked", "reason": "budget"}, headers=ceo)).json()["open_items"] == 1
    await db_session.execute(text("UPDATE tasks SET status = 'completed', completed_at = now() WHERE id = :i"), {"i": made["id"]})
    await db_session.commit()
    assert await flow.spawn_next(db_session, uuid.UUID(made["id"])) is None
    open_titles = (await db_session.execute(text("SELECT count(*) FROM tasks WHERE title = 'Creators check-in' AND status = 'open'"))).scalar()
    assert open_titles == 0
    # Restart: the series gets its next item, once.
    back = (await api.put(f"{BASE}/channels/{cid}/state", json={"state": "on_track"}, headers=ceo)).json()
    assert back["resumed"] == 1
    assert (await db_session.execute(text("SELECT count(*) FROM tasks WHERE title = 'Creators check-in' AND status = 'open'"))).scalar() == 1
    again = (await api.put(f"{BASE}/channels/{cid}/state", json={"state": "at_risk"}, headers=ceo)).json()
    assert again["resumed"] == 0
    log = (await api.get(f"{BASE}/motions/be-found/log", headers=ceo)).json()
    assert any("restarted: 1 recurring item made again" in e["text"] for e in log)
