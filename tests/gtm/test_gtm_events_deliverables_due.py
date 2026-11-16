"""Event deliverables due (T4): GET /events/my-deliverables. Buckets, own rows only, workspace, Finance refused, works with tasks off. Read only; sends nothing."""
from __future__ import annotations

from datetime import date

from sqlalchemy import func, select

from gtm.modules.events import checklist, config, deliverables
from gtm.modules.events.models import EventChecklistItemRecord
from gtm.modules.outreach.system_tasks import tasks as task_table
from tests.gtm.factories import make_user
from tests.gtm.test_gtm_events_finance_role import full, person  # noqa: F401  (the whole-app client and token helper)
from tests.gtm.test_gtm_events_foundation import NOW, new_event

TODAY = date(2026, 11, 16)


async def item(session, event, owner, label, due, status="pending"):
    row = await checklist.add(session, event, stage="Confirmed", label=label, group=None, required=False, owner_id=owner, due_date=due, now=NOW)
    row.status = status
    await session.flush()
    return row


def labels(rows):
    return [r.title for r in rows]


async def test_items_land_in_buckets_while_tasks_are_off(db_session):
    me = await make_user(db_session, role="ae")
    event = await new_event(db_session, me, name="London Summit")
    await item(db_session, event, me, "Late", date(2026, 11, 10))
    await item(db_session, event, me, "Today", TODAY)
    await item(db_session, event, me, "Soon", date(2026, 11, 30))
    await item(db_session, event, me, "Edge", date(2026, 11, 30))
    await item(db_session, event, me, "Far", date(2026, 12, 1))  # 15 days out: not shown
    await item(db_session, event, me, "Done", date(2026, 11, 10), status="done")
    await item(db_session, event, me, "No date", None)
    out = await deliverables.build(db_session, me, TODAY)
    assert (out.workspace, labels(out.overdue), labels(out.due_today), labels(out.next_14_days)) == ("sales", ["Late"], ["Today"], ["Edge", "Soon"])
    assert {r.kind for r in out.overdue + out.due_today + out.next_14_days} == {"item"}
    assert all(r.event_name == "London Summit" and r.event_id == event.id for r in out.overdue)
    assert (await config.get(db_session))["tasks_enabled"] is False


async def test_only_the_callers_own_rows(db_session):
    me, other = await make_user(db_session, role="ae"), await make_user(db_session, role="ae")
    event = await new_event(db_session, me)
    await item(db_session, event, other, "Theirs", TODAY)
    await item(db_session, event, me, "Mine", TODAY)
    assert labels((await deliverables.build(db_session, me, TODAY)).due_today) == ["Mine"]
    assert labels((await deliverables.build(db_session, other, TODAY)).due_today) == ["Theirs"]


async def test_a_task_and_its_item_show_once_as_the_task_and_a_null_record_task_is_fine(db_session):
    me = await make_user(db_session, role="ae")
    event = await new_event(db_session, me, name="Paris Expo")
    await config.save(db_session, me, approval_chain=None, tasks_enabled=True, now=NOW)
    row = await item(db_session, event, me, "Artwork", date(2026, 11, 14))
    await checklist.sync_tasks(db_session, event, NOW)
    out = await deliverables.build(db_session, me, TODAY)
    assert [(r.kind, r.title, r.event_name) for r in out.overdue] == [("task", "Artwork", "Paris Expo")]  # the event's name is not repeated in the title
    assert out.overdue[0].task_id is not None and out.overdue[0].event_id == event.id
    assert (await db_session.scalar(select(func.count()).select_from(EventChecklistItemRecord).where(EventChecklistItemRecord.id == row.id))) == 1
    # a closed task disappears from the list and its open item takes its place
    await db_session.execute(task_table.update().where(task_table.c.entity_id == event.id).values(status="done"))
    assert [r.kind for r in (await deliverables.build(db_session, me, TODAY)).overdue] == ["item"]


async def test_workspace_follows_the_person_and_tasks_are_filtered_by_theirs(db_session):
    mk, ae = await make_user(db_session, role="marketing"), await make_user(db_session, role="ae")
    event = await new_event(db_session, ae)
    await config.save(db_session, ae, approval_chain=None, tasks_enabled=True, now=NOW)
    await item(db_session, event, mk, "Booth screen", TODAY)
    await item(db_session, event, ae, "Sales item", TODAY)
    await checklist.sync_tasks(db_session, event, NOW)
    marketing, sales = await deliverables.build(db_session, mk, TODAY), await deliverables.build(db_session, ae, TODAY)
    assert (marketing.workspace, labels(marketing.due_today)) == ("marketing", ["Booth screen"])
    assert (sales.workspace, labels(sales.due_today)) == ("sales", ["Sales item"])
    assert (await deliverables.build(db_session, mk, TODAY, "sales")).due_today == []  # the marketing person's rows are not in Sales' list
    assert labels((await deliverables.build(db_session, mk, TODAY, "marketing")).due_today) == ["Booth screen"]


async def test_endpoint_returns_the_callers_list_and_finance_is_refused(full, db_session):  # noqa: F811
    me, token = await person(db_session, "ae")
    event = await new_event(db_session, me, name="Berlin Forum")
    await item(db_session, event, me, "Visa", date(2026, 11, 20))
    _, finance = await person(db_session, "finance")
    await db_session.commit()
    ok = await full.get("/api/v2/events/my-deliverables", params={"today": "2026-11-16"}, headers=token)
    assert ok.status_code == 200, ok.text
    body = ok.json()
    assert [(r["title"], r["event_name"], r["bucket"]) for r in body["next_14_days"]] == [("Visa", "Berlin Forum", "next_14_days")] and body["overdue"] == []
    refused = await full.get("/api/v2/events/my-deliverables", headers=finance)
    assert refused.status_code == 403
    assert (await full.get("/api/v2/events/my-deliverables")).status_code == 401
