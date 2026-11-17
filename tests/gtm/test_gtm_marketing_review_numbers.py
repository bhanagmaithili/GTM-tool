"""A6-3: monthly review-site numbers typed in by hand (source 'manual'), never over a synced value, edits journaled; and the monthly reminder task for the channel owner."""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select, text

from gtm.modules.marketing_plan import review_reminder
from gtm.modules.marketing_plan.metric_models import MetricValueRecord
from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord, LogRecord
from gtm.modules.tasks.repo import tasks
from gtm.platform import workspace
from gtm.platform.types import utc_now_naive
from tests.gtm.factories import bearer, make_user, token_for

URL = "/api/v2/marketing/control/review-numbers"
MARKETING = {workspace.HEADER: "marketing"}


async def _person(session, role):
    user = await make_user(session, role=role)
    await session.execute(text("INSERT INTO user_permissions (user_id, capability, allowed) VALUES (:id, 'marketing_workspace', true)"), {"id": user})
    return user, {**bearer(token_for(user, role)), **MARKETING}


async def _plan(session, owner=None):
    motion = MotionRecord(key="be-found", letter="A", name="Be found", sort_order=1)
    session.add(motion)
    await session.flush()
    session.add(ChannelRecord(motion_id=motion.id, name="Review sites (G2, Capterra, Gartner Peer Insights)", owner_user_id=owner, state="planned"))
    await session.commit()
    return motion


def _month(back=1):
    first = utc_now_naive().replace(day=1)
    for _ in range(back):
        first = (first - timedelta(days=1)).replace(day=1)
    return first.strftime("%Y-%m")


async def test_a_marketing_person_enters_a_month_and_edits_it(api, db_session):
    user, headers = await _person(db_session, "marketing")
    await _plan(db_session, owner=user)
    month = _month()
    body = {"month": month, "entries": [{"site": "capterra", "field": "count", "value": 41}, {"site": "capterra", "field": "rating", "value": 4.6}]}
    done = (await api.put(URL, headers=headers, json=body)).json()
    assert done["saved"] == 2 and done["skipped_synced"] == []
    rows = (await db_session.scalars(select(MetricValueRecord).where(MetricValueRecord.metric_key.like("review_capterra_%")))).all()
    assert {r.metric_key: (float(r.value), r.source) for r in rows} == {"review_capterra_count": (41.0, "manual"), "review_capterra_rating": (4.6, "manual")}
    assert all(r.as_of == datetime.strptime(month, "%Y-%m") and r.entered_by_id == user for r in rows)
    body["entries"] = [{"site": "capterra", "field": "count", "value": 43}]
    assert (await api.put(URL, headers=headers, json=body)).json()["saved"] == 1
    shown = (await api.get(URL, headers=headers, params={"month": month})).json()
    capterra = next(s for s in shown["sites"] if s["site"] == "capterra")
    assert next(c for c in capterra["cells"] if c["field"] == "count")["value"] == 43 and len(rows) == 2
    log = (await db_session.scalars(select(LogRecord.text))).all()
    assert any("from 41 to 43" in line for line in log), "the edit is journaled"


async def test_a_synced_value_is_never_overwritten(api, db_session):
    user, headers = await _person(db_session, "marketing_head")
    await _plan(db_session)
    month = _month()
    db_session.add(MetricValueRecord(metric_key="review_g2_count", value=120, as_of=datetime.strptime(month, "%Y-%m"), source="g2 sync"))
    await db_session.commit()
    done = (await api.put(URL, headers=headers, json={"month": month, "entries": [{"site": "g2", "field": "count", "value": 5}, {"site": "g2", "field": "new", "value": 3}]})).json()
    assert done["saved"] == 1 and done["skipped_synced"] == ["g2/count"]
    g2 = next(s for s in done["numbers"]["sites"] if s["site"] == "g2")
    cell = next(c for c in g2["cells"] if c["field"] == "count")
    assert cell["value"] == 120 and cell["locked"] is True


async def test_bad_numbers_and_future_months_are_refused(api, db_session):
    _, headers = await _person(db_session, "marketing")
    await _plan(db_session)
    for entry in ({"site": "g2", "field": "rating", "value": 7}, {"site": "g2", "field": "count", "value": 1.5}, {"site": "nope", "field": "count", "value": 1}):
        assert (await api.put(URL, headers=headers, json={"month": _month(), "entries": [entry]})).status_code == 422
    future = (utc_now_naive().replace(day=1) + timedelta(days=40)).strftime("%Y-%m")
    assert (await api.put(URL, headers=headers, json={"month": future, "entries": [{"site": "g2", "field": "count", "value": 1}]})).status_code == 422


async def test_only_marketing_and_admins_reach_the_card(api, db_session):
    for role in ("ae", "sdr", "partnerships", "viewer"):
        _, headers = await _person(db_session, role)
        assert (await api.get(URL, headers=headers)).status_code == 403, role
        assert (await api.put(URL, headers=headers, json={"month": _month(), "entries": [{"site": "g2", "field": "count", "value": 1}]})).status_code == 403, role
    _, admin = await _person(db_session, "admin")
    assert (await api.get(URL, headers=admin)).status_code == 200


async def test_one_reminder_per_month_for_the_channel_owner(db_session):
    owner = await make_user(db_session, role="marketing")
    await _plan(db_session, owner=owner)
    now = utc_now_naive().replace(day=1, hour=9)
    assert await review_reminder.make_reminder(db_session, now) is True
    assert await review_reminder.make_reminder(db_session, now + timedelta(days=3)) is False
    await db_session.commit()
    (row,) = (await db_session.execute(select(tasks.c.assigned_to_id, tasks.c.due_at, tasks.c.workspace).where(tasks.c.source == review_reminder.TASK_SOURCE))).all()
    assert row.assigned_to_id == owner and row.workspace == workspace.MARKETING and row.due_at == now.replace(hour=0, minute=0, second=0, microsecond=0)


async def test_with_no_owner_the_reminder_waits_in_needs_a_person(db_session):
    await _plan(db_session)
    assert await review_reminder.make_reminder(db_session, utc_now_naive()) is True
    await db_session.commit()
    (row,) = (await db_session.execute(select(tasks.c.assigned_to_id, tasks.c.action_payload).where(tasks.c.source == review_reminder.TASK_SOURCE))).all()
    assert row.assigned_to_id is None and row.action_payload["owner_role"] == "to_assign"
