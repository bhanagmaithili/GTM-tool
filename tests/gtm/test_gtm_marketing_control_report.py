"""Ask 20: the per-motion report (what it holds, who it is for) and Raghav's Friday summary; marketing admins only, nothing is sent."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import text

from gtm.platform.types import utc_now_naive
from tests.gtm.test_gtm_marketing_control import _person, _task
from tests.gtm.test_gtm_marketing_control_edit import BASE, _plan


async def test_the_friday_summary_lists_owners_waiting_escalations_and_verdict_status(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    harika, plain = await _person(db_session, "marketing", name="Harika")
    vinay, _ = await _person(db_session, "marketing", name="Vinay")
    await _plan(db_session, harika)
    now = utc_now_naive()
    monday = (now - timedelta(days=now.weekday())).replace(hour=12, minute=0, second=0, microsecond=0)
    monday = max(monday, now.replace(day=1, hour=12, minute=0, second=0, microsecond=0))  # period=month is the calendar month: on the 1st to 6th, this week's Monday can be last month's
    await _task(db_session, harika, "Done post", monday + timedelta(minutes=1), status="completed")
    await _task(db_session, vinay, "Next post", monday + timedelta(days=6))
    await _task(db_session, vinay, "Old item", monday - timedelta(days=10))
    await db_session.execute(text("UPDATE tasks SET due_at = :d WHERE title = 'Old item'"), {"d": now - timedelta(days=10)})
    await _task(db_session, harika, "Approve me", monday + timedelta(days=1), status="needs_approval")
    await db_session.execute(text("UPDATE tasks SET approver_id = :a WHERE title = 'Approve me'"), {"a": vinay})
    await db_session.commit()
    summary = (await api.get(f"{BASE}/friday-summary?period=month", headers=ceo)).json()
    motion = next(m for m in summary["motions"] if m["motion_key"] == "be-found")
    assert motion["verdict"] is None and motion["verdict_due"] is True
    by_owner = {o["owner"]["name"]: o for o in motion["owners"]}
    assert by_owner["Harika"]["done"] >= 1 and by_owner["Vinay"]["overdue"] >= 1
    assert [e["title"] for e in motion["escalations"]] == ["Old item"] and motion["escalations"][0]["days_overdue"] >= 8
    assert [w["title"] for w in motion["waiting"]] == ["Approve me"]
    assert (await api.get(f"{BASE}/friday-summary", headers=plain)).status_code == 403


async def test_a_motion_report_holds_chosen_parts_and_recipients_and_leaves_a_trail(api, db_session):
    _, ceo = await _person(db_session, "ceo")
    harika, plain = await _person(db_session, "marketing", name="Harika")
    raghav, _ = await _person(db_session, "marketing_head", name="Raghav")
    await _plan(db_session, harika)
    url = f"{BASE}/motions/be-found/report"
    fresh = (await api.get(url, headers=ceo)).json()
    assert set(fresh["sections"]) == {"verdict", "owners", "waiting", "escalations"} and fresh["recipients"] == []
    assert (await api.put(url, json={"sections": ["nonsense"]}, headers=ceo)).status_code == 422
    saved = (await api.put(url, json={"sections": ["owners", "escalations"], "recipients": [str(raghav)]}, headers=ceo)).json()
    assert saved["sections"] == ["owners", "escalations"] and [r["name"] for r in saved["recipients"]] == ["Raghav"]
    preview = (await api.get(f"{url}/preview", headers=ceo)).json()
    assert preview["sections"] == ["owners", "escalations"] and preview["motion_key"] == "be-found"
    log = (await api.get(f"{BASE}/motions/be-found/log", headers=ceo)).json()
    assert any("report" in e["text"] for e in log)
    for method, target in ((api.get, url), (api.get, f"{url}/preview")):
        assert (await method(target, headers=plain)).status_code == 403
    assert (await api.put(url, json={"sections": []}, headers=plain)).status_code == 403
    assert (await api.get(f"{BASE}/motions/nope/report", headers=ceo)).status_code == 404
