"""Event deliverables T1: tasks follow Add item / edits / date changes, dues follow the event's start, new template items. Sends nothing."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from sqlalchemy import select, text

from gtm.modules.events import checklist, config, foundation_api, service
from gtm.modules.events import vocabulary as v
from gtm.modules.events.schemas import EventChange
from gtm.modules.outreach.system_tasks import tasks as task_table
from tests.gtm.factories import make_user
from tests.gtm.test_gtm_events_foundation import NOW, actor_of, new_event

NEW_KEYS = {"artwork_to_supplier", "screen_content", "keynote_details", "pass_registration", "visa_travel_docs", "shipping_cutoff"}


async def tasks_for(session, item):
    keys = (checklist.task_key(item.id), checklist.task_key(item.id) + checklist.CLOSED_BY_ITEM)  # a task the item itself closed keeps a ":closed" key
    return (await session.execute(select(task_table.c.status, task_table.c.due_at, task_table.c.assigned_to_id).where(task_table.c.system_key.in_(keys)).order_by(task_table.c.status, task_table.c.id))).all()


async def switch(session, owner, on):
    await config.save(session, owner, approval_chain=None, tasks_enabled=on, now=NOW)


async def add(session, event, owner, **kw):
    return await checklist.add(session, event, stage="Confirmed", label="Artwork", group=None, required=False, owner_id=owner, due_date=kw.get("due"), now=NOW)


async def test_add_makes_a_task_only_when_on_and_dated(db_session):
    owner = await make_user(db_session, role="admin")
    event = await new_event(db_session, owner)
    off = await add(db_session, event, owner, due=date(2026, 11, 20))
    assert await tasks_for(db_session, off) == []  # switch OFF: nothing
    await switch(db_session, owner, True)
    dated = await add(db_session, event, owner, due=date(2026, 11, 20))
    undated = await add(db_session, event, owner)
    assert [(t.status, t.due_at, t.assigned_to_id) for t in await tasks_for(db_session, dated)] == [("open", datetime(2026, 11, 20, 18, 29, 59), owner)]  # the END of the day in India (23:59:59 IST), as UTC
    assert await tasks_for(db_session, undated) == []  # no due date, no task
    assert len(await tasks_for(db_session, off)) == 1  # the first sync after the switch also picks up the older dated item
    assert await checklist.sync_tasks(db_session, event, NOW) == 0  # idempotent: one open task each


async def test_sync_is_a_noop_while_off(db_session):
    owner = await make_user(db_session, role="admin")
    event = await new_event(db_session, owner)
    await checklist.generate(db_session, event, NOW)
    assert await checklist.sync_tasks(db_session, event, NOW) == 0
    assert (await db_session.scalars(select(task_table.c.id).where(task_table.c.entity_id == event.id))).all() == []


async def test_due_edit_moves_the_task_and_a_new_date_creates_it(db_session):
    owner, other = await make_user(db_session, role="admin"), await make_user(db_session, role="marketing")
    event = await new_event(db_session, owner)
    await switch(db_session, owner, True)
    item = await add(db_session, event, owner)
    assert await tasks_for(db_session, item) == []
    await checklist.change(db_session, event, item.id, {"due_date": date(2026, 11, 25)}, NOW)
    assert [t.due_at.date() for t in await tasks_for(db_session, item)] == [date(2026, 11, 25)]
    await checklist.change(db_session, event, item.id, {"due_date": date(2026, 11, 22)}, NOW)
    rows = await tasks_for(db_session, item)
    assert [t.due_at.date() for t in rows] == [date(2026, 11, 22)]  # moved, not duplicated
    await checklist.change(db_session, event, item.id, {"owner_id": other}, NOW)
    assert [t.assigned_to_id for t in await tasks_for(db_session, item)] == [other]


async def test_item_done_closes_task_but_task_done_never_closes_item(db_session):
    owner = await make_user(db_session, role="admin")
    event = await new_event(db_session, owner)
    await switch(db_session, owner, True)
    closed, kept = await add(db_session, event, owner, due=date(2026, 11, 20)), await add(db_session, event, owner, due=date(2026, 11, 21))
    await checklist.change(db_session, event, closed.id, {"status": "done"}, NOW)
    assert [t.status for t in await tasks_for(db_session, closed)] == ["completed"]
    await db_session.execute(text("UPDATE tasks SET status = 'completed', completed_at = :at WHERE system_key = :k"), {"at": NOW, "k": checklist.task_key(kept.id)})
    await foundation_api._detail(db_session, event.id, await actor_of(db_session, owner))  # the page read no longer reconciles
    await db_session.refresh(kept)
    assert kept.status == "pending" and kept.done_at is None
    await checklist.sync_tasks(db_session, event, NOW)
    await db_session.refresh(kept)
    assert kept.status == "pending"
    await checklist.change(db_session, event, kept.id, {"status": "pending", "label": "Artwork 2"}, NOW)
    assert [t.status for t in await tasks_for(db_session, kept)] == ["completed"]  # a ticked task stays closed while the item's owner and due date are unchanged
    await checklist.change(db_session, event, kept.id, {"due_date": date(2026, 11, 25)}, NOW)
    assert sorted(t.status for t in await tasks_for(db_session, kept)) == ["completed", "open"]  # the due date changed: a fresh task, item untouched
    await db_session.refresh(kept)
    assert kept.status == "pending"


async def test_start_date_set_then_changed_recomputes_only_template_defaults(db_session):
    owner = await make_user(db_session, role="admin")
    event = await new_event(db_session, owner, date_start=None, date_end=None)
    await checklist.generate(db_session, event, NOW)
    items = {i.template_key: i for i in await checklist.items(db_session, event.id)}
    assert all(i.due_date is None for i in items.values())
    await service.change(db_session, event.id, EventChange(date_start=date(2026, 12, 1), date_end=date(2026, 12, 3)), NOW)
    assert items["gifts"].due_date == date(2026, 11, 17) and items["artwork_to_supplier"].due_date == date(2026, 11, 10)
    assert items["contract_vat"].due_date is None and items["expected_cost"].due_date is None  # no offset: never dated
    typed = items["gifts"]
    typed.due_date = date(2026, 11, 29)  # a person typed this one
    await service.change(db_session, event.id, EventChange(date_start=date(2026, 12, 10), date_end=date(2026, 12, 12)), NOW)
    assert items["artwork_to_supplier"].due_date == date(2026, 11, 19)  # default moved
    assert items["travellers"].due_date == date(2026, 11, 10)
    assert typed.due_date == date(2026, 11, 29)  # typed date stays
    await checklist.change(db_session, event, items["shipping"].id, {"status": "done"}, NOW)
    await service.change(db_session, event.id, EventChange(date_start=date(2026, 12, 20), date_end=date(2026, 12, 22)), NOW)
    assert items["shipping"].due_date == date(2026, 11, 26)  # closed items stay as they were


async def test_date_change_moves_open_tasks(db_session):
    owner = await make_user(db_session, role="admin")
    event = await new_event(db_session, owner)
    await switch(db_session, owner, True)
    await checklist.generate(db_session, event, NOW)
    item = next(i for i in await checklist.items(db_session, event.id) if i.template_key == "visa_travel_docs")
    before = (await tasks_for(db_session, item))[0].due_at.date()
    assert before == date(2026, 12, 1) - timedelta(days=45)
    await service.change(db_session, event.id, EventChange(date_start=date(2026, 12, 8), date_end=date(2026, 12, 9)), NOW)
    assert [t.due_at.date() for t in await tasks_for(db_session, item)] == [date(2026, 12, 8) - timedelta(days=45)]


async def test_new_template_items_added_once_by_key_and_not_required(db_session):
    owner = await make_user(db_session, role="admin")
    event = await new_event(db_session, owner)
    old = [e for e in v.DEFAULT_TEMPLATE if e["key"] not in NEW_KEYS]
    assert len(v.DEFAULT_TEMPLATE) - len(old) == 6
    new = {e["key"]: e for e in v.DEFAULT_TEMPLATE if e["key"] in NEW_KEYS}
    assert set(new) == NEW_KEYS and all(not e["required"] and e["owner_function"] == "events" and e["owner_kind"] == "marketing" for e in new.values())
    assert {k: e["offset_days"] for k, e in new.items()} == {"artwork_to_supplier": 21, "screen_content": 21, "keynote_details": 30, "pass_registration": 21, "visa_travel_docs": 45, "shipping_cutoff": 21}
    assert new["shipping_cutoff"]["label"].startswith("Shipping cut-off date from the organiser") and next(e for e in v.DEFAULT_TEMPLATE if e["key"] == "shipping")["label"] != new["shipping_cutoff"]["label"]
    # An event built before the new items existed: generate adds only the missing ones, once.
    await checklist.generate(db_session, event, NOW)
    from gtm.modules.events.models import EventChecklistItemRecord as I

    await db_session.execute(I.__table__.delete().where(I.template_key.in_(NEW_KEYS)))
    assert await checklist.generate(db_session, event, NOW) == 6
    assert await checklist.generate(db_session, event, NOW) == 0


async def test_confirmed_gate_required_set_is_unchanged(db_session):
    required = {e["key"] for e in v.DEFAULT_TEMPLATE if e["required"]}
    assert required == {"expected_cost", "quote_requested", "contract_signatory", "contract_payment_routing", "contract_cost_caps", "contract_exclusions", "contract_vat", "agreement_signed"}
    owner = await make_user(db_session, role="admin")
    event = await new_event(db_session, owner)
    await checklist.generate(db_session, event, NOW)
    assert {i.template_key for i in checklist.open_required(await checklist.items(db_session, event.id), "Confirmed")} == required
