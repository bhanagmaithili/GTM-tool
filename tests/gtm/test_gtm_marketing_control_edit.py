"""The Control panel's writes (CP1b): verdict with a reason, plan edits, park and restart, action items, the Review log and the audit trail; marketing admins only."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import text

from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord
from gtm.platform.types import utc_now_naive
from tests.gtm.test_gtm_marketing_control import MARKETING, _person

BASE = "/api/v2/marketing/control"


async def _plan(session, lead):
    motion = MotionRecord(key="be-found", letter="A", name="Be found", goal="Double clicks.", lead_user_ids=[str(lead)], sort_order=1, program_value="be-found")
    session.add(motion)
    await session.flush()
    channel = ChannelRecord(motion_id=motion.id, name="Blog articles", owner_user_id=lead, state="on_track")
    session.add(channel)
    await session.commit()
    return channel.id


async def test_a_verdict_needs_a_reason_and_is_logged_with_who_and_when(api, db_session):
    _, ceo = await _person(db_session, "ceo", name="Rakesh")
    owner, _ = await _person(db_session, "marketing")
    await _plan(db_session, owner)
    url = f"{BASE}/motions/be-found/verdict"
    assert (await api.put(url, json={"verdict": "working", "reason": "  "}, headers=ceo)).status_code == 422
    assert (await api.put(url, json={"verdict": "working"}, headers=ceo)).status_code == 422
    header = (await api.put(url, json={"verdict": "too_early", "reason": "Two weeks of data."}, headers=ceo)).json()
    assert header["verdict"] == "too_early" and header["verdict_set_by"]["name"] == "Rakesh" and header["verdict_due"] is False
    log = (await api.get(f"{BASE}/motions/be-found/log", headers=ceo)).json()
    assert [(e["kind"], e["text"], e["by"]["name"]) for e in log] == [("verdict", "Verdict set to Too early to call. Two weeks of data.", "Rakesh")]
    await db_session.execute(text("UPDATE mp_motion SET verdict_set_at = :t"), {"t": utc_now_naive() - timedelta(days=8)})
    await db_session.commit()
    assert (await api.get(f"{BASE}/motions/be-found", headers=ceo)).json()["header"]["verdict_due"] is True


async def test_channel_edit_reassign_park_and_restart_leave_a_trail(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    harika, _ = await _person(db_session, "marketing", name="Harika")
    cid = await _plan(db_session, harika)
    added = await api.post(f"{BASE}/motions/be-found/channels", json={"name": "Podcast", "state": "parked"}, headers=ceo)
    assert added.status_code == 422  # parked needs a reason
    added = await api.post(f"{BASE}/motions/be-found/channels", json={"name": "Podcast", "state": "planned", "works_in": "my_day"}, headers=ceo)
    assert added.status_code == 201 and added.json()["state"] == "planned"
    assert (await api.post(f"{BASE}/motions/be-found/channels", json={"name": "Podcast"}, headers=ceo)).status_code == 422  # duplicate name
    assert (await api.patch(f"{BASE}/channels/{cid}", json={"works_in": "nowhere"}, headers=ceo)).status_code == 422
    changed = (await api.patch(f"{BASE}/channels/{cid}", json={"owner_user_id": None, "owner_note": "Demo team", "tool": "Webflow"}, headers=ceo)).json()
    assert changed["owner"] is None and changed["owner_note"] == "Demo team" and changed["tool"] == "Webflow"
    assert (await api.put(f"{BASE}/channels/{cid}/state", json={"state": "parked"}, headers=ceo)).status_code == 422
    parked = (await api.put(f"{BASE}/channels/{cid}/state", json={"state": "parked", "reason": "budget"}, headers=ceo)).json()
    assert parked["channel"]["group"] == "parked" and parked["channel"]["state_reason"] == "budget" and parked["open_items"] == 0
    back = (await api.put(f"{BASE}/channels/{cid}/state", json={"state": "on_track"}, headers=ceo)).json()
    assert back["channel"]["group"] == "planned" and back["channel"]["live"]["state"] == "not_started" and back["channel"]["state_reason"] is None  # restarted, but no record shows work yet: the filter group follows the facts
    trail = (await api.get(f"{BASE}/trail", params={"record_id": cid}, headers=ceo)).json()
    actions = {t["action"] for t in trail}
    assert {"reassign", "park", "restart"} <= actions
    park_row = next(t for t in trail if t["action"] == "park" and t["field"] == "state")
    assert (park_row["old_value"], park_row["new_value"]) == ("On track", "Parked")
    texts = [e["text"] for e in (await api.get(f"{BASE}/motions/be-found/log", headers=ceo)).json()]
    assert any("Parked the channel Blog articles: budget." in t for t in texts) and any("Restarted the channel Blog articles" in t for t in texts)
    assert any("Added the channel Podcast" in t for t in texts) and any("now belongs to Demo team" in t for t in texts)


async def test_action_items_are_marketing_tasks_that_move_with_their_owner_and_date(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    harika, harika_h = await _person(db_session, "marketing", name="Harika")
    avinash, _ = await _person(db_session, "marketing", name="Avinash")
    cid = await _plan(db_session, harika)
    due = (utc_now_naive() + timedelta(days=3)).isoformat()
    bad = await api.post(f"{BASE}/motions/be-found/items", json={"title": "Post", "channel": "Nope"}, headers=ceo)
    assert bad.status_code == 422
    made = await api.post(f"{BASE}/motions/be-found/items", json={"title": "Write post", "channel": "Blog articles", "owner_id": str(harika), "due_at": due, "item_type": "conversion_fix", "done_when": "Published"}, headers=ceo)
    assert made.status_code == 201
    item = made.json()["item"]
    assert item["owner"]["name"] == "Harika" and item["conversion"] is True and item["done_when"] == "Published" and item["status"] == "todo"
    mine = (await api.get("/api/v2/tasks/queue", headers=harika_h)).json()["items"]
    assert [t["title"] for t in mine] == ["Write post"]  # in the owner's Tasks
    moved = (await api.patch(f"{BASE}/motions/be-found/items/{item['id']}", json={"owner_id": str(avinash), "due_at": (utc_now_naive() + timedelta(days=9)).isoformat()}, headers=ceo)).json()["item"]
    assert moved["owner"]["name"] == "Avinash"
    assert (await api.get("/api/v2/tasks/queue", headers=harika_h)).json()["items"] == []
    trail = (await api.get(f"{BASE}/trail", params={"record_id": item["id"]}, headers=ceo)).json()
    assert {"create", "reassign"} <= {t["action"] for t in trail}
    assert (await api.patch(f"{BASE}/motions/be-found/items/{item['id']}", json={"owner_id": None}, headers=ceo)).status_code == 422
    await api.put(f"{BASE}/channels/{cid}/state", json={"state": "blocked", "reason": "payment"}, headers=ceo)
    page = (await api.get(f"{BASE}/motions/be-found", headers=ceo)).json()
    assert page["items"][0]["channel_parked"] is True
    parked = (await api.put(f"{BASE}/channels/{cid}/state", json={"state": "parked", "reason": "payment"}, headers=ceo)).json()
    assert parked["open_items"] == 1


async def test_motion_lead_and_goal_change_is_logged(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    harika, _ = await _person(db_session, "marketing", name="Harika")
    await _plan(db_session, harika)
    header = (await api.patch(f"{BASE}/motions/be-found", json={"goal": "Triple clicks.", "lead_user_ids": [str(harika)], "lead_note": ""}, headers=ceo)).json()
    assert header["goal"] == "Triple clicks." and header["leads"][0]["name"] == "Harika"
    assert (await api.patch(f"{BASE}/motions/be-found", json={"lead_user_ids": ["00000000-0000-4000-8000-000000000001"]}, headers=ceo)).status_code == 404
    assert any("changed the goal" in e["text"] for e in (await api.get(f"{BASE}/motions/be-found/log", headers=ceo)).json())
    assert (await api.get(f"{BASE}/motions/nope/log", headers=ceo)).status_code == 404


async def test_nobody_but_marketing_admins_can_write_or_read_the_log(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    _, raghav = await _person(db_session, "marketing_head", grant=True)
    harika, _ = await _person(db_session, "marketing")
    cid = await _plan(db_session, harika)
    blocked = [await _person(db_session, r) for r in ("marketing_head", "marketing", "admin", "superadmin", "sales_head", "sdr")]
    calls = [
        ("put", f"{BASE}/motions/be-found/verdict", {"verdict": "working", "reason": "x"}), ("patch", f"{BASE}/motions/be-found", {"goal": "x"}),
        ("post", f"{BASE}/motions/be-found/channels", {"name": "X"}), ("patch", f"{BASE}/channels/{cid}", {"tool": "x"}),
        ("put", f"{BASE}/channels/{cid}/state", {"state": "on_track"}), ("post", f"{BASE}/motions/be-found/items", {"title": "x"}),
        ("get", f"{BASE}/motions/be-found/log", None), ("get", f"{BASE}/trail?record_id={cid}", None),
    ]
    for method, url, body in calls:
        for _, headers in blocked:
            assert (await getattr(api, method)(url, headers=headers, **({"json": body} if body else {}))).status_code == 403, (method, url)
    ok = await api.put(f"{BASE}/motions/be-found/verdict", json={"verdict": "working", "reason": "Raghav's call"}, headers=raghav)
    assert ok.status_code == 200 and ok.json()["verdict_set_by"] is not None
    sales_header = {k: v for k, v in ceo.items() if k != next(iter(MARKETING))}
    assert (await api.put(f"{BASE}/motions/be-found/verdict", json={"verdict": "working", "reason": "x"}, headers=sales_header)).status_code == 403  # Marketing workspace only
