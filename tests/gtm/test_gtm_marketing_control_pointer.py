"""Ask 25: a channel that points at another motion (the Events channel on Be there) reads that motion's numbers and counts as Running when it says See Events tab."""
from __future__ import annotations

from datetime import timedelta

from gtm.modules.events.models import EventChecklistItemRecord, EventRecord
from gtm.modules.marketing_plan.models import MotionRecord
from gtm.platform.types import utc_now_naive
from tests.gtm.test_gtm_marketing_control import _person
from tests.gtm.test_gtm_marketing_control_edit import BASE, _plan


async def test_a_channel_pointing_at_events_reads_event_count_next_event_and_checklist(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    harika, plain = await _person(db_session, "marketing")
    cid = await _plan(db_session, harika)
    db_session.add(MotionRecord(key="events", letter=None, name="Events", sort_order=5))
    today = utc_now_naive().date()
    soon, later, past, partner = (EventRecord(name=n, date_start=today + timedelta(days=d), date_end=today + timedelta(days=d + 1), workspace=w)
                                  for n, d, w in (("London CCO", 10, "sales"), ("Boston", 40, "sales"), ("Old show", -30, "sales"), ("Partner day", 5, "partner")))
    db_session.add_all([soon, later, past, partner])
    await db_session.flush()
    db_session.add_all([EventChecklistItemRecord(event_id=soon.id, stage="Approved", label=f"Item {i}", status=s, workspace="sales") for i, s in enumerate(("done", "pending", "not_needed", "pending"))]
                       + [EventChecklistItemRecord(event_id=partner.id, stage="Approved", label="Hidden", status="done", workspace="partner")])
    await db_session.commit()

    assert (await api.patch(f"{BASE}/channels/{cid}", json={"points_to_motion": "nowhere"}, headers=ceo)).status_code == 422
    assert (await api.patch(f"{BASE}/channels/{cid}", json={"points_to_motion": "be-found"}, headers=ceo)).status_code == 422  # not its own motion
    row = (await api.patch(f"{BASE}/channels/{cid}", json={"points_to_motion": "events"}, headers=ceo)).json()
    pointer = row["pointer"]
    assert pointer["motion_key"] == "events" and pointer["events"] == 2 and pointer["next_event"]["name"] == "London CCO"
    assert (pointer["checklist_done"], pointer["checklist_total"]) == (2, 4)  # the partner event and its item are not counted
    # The See Events tab state counts as Running.
    state = (await api.put(f"{BASE}/channels/{cid}/state", json={"state": "see_events"}, headers=ceo)).json()["channel"]
    assert state["state_label"] == "See Events tab" and state["group"] == "running"
    page = (await api.get(f"{BASE}/motions/be-found", headers=ceo)).json()
    assert next(c for c in page["channels"] if c["id"] == str(cid))["pointer"]["events"] == 2
    overview = (await api.get(f"{BASE}/overview", headers=ceo)).json()
    assert any(c["pointer"] for c in overview["channels"])
    assert (await api.get(f"{BASE}/motions/be-found", headers=plain)).status_code == 403
