"""Event tasks: switching on makes the tasks for items already owned and dated, once; the hourly sweep keeps them in line; both are no-ops while OFF."""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import func, select

from gtm.modules.events import checklist, config, task_sweep
from gtm.modules.events import vocabulary as v
from gtm.modules.outreach.system_tasks import tasks as task_table
from tests.gtm.factories import make_user
from tests.gtm.test_gtm_events import NOW
from tests.gtm.test_gtm_events_foundation import new_event


async def event_task_count(session) -> int:
    return await session.scalar(select(func.count()).select_from(task_table).where(task_table.c.entity_type == "event", task_table.c.status == "open"))


async def owned_dated_items(session, admin):
    """An event whose generated items are owned and dated (the switch is OFF, so no task exists yet). Returns the event and how many tasks they call for."""
    event = await new_event(session, admin)
    await checklist.generate(session, event, NOW)
    for item in (await checklist.items(session, event.id))[:2]:
        await checklist.change(session, event, item.id, {"owner_id": admin, "due_date": date.today() + timedelta(days=3)}, NOW)
    await session.commit()
    wanted = [i for i in await checklist.items(session, event.id) if i.owner_id and i.due_date and i.status not in v.CLOSED_ITEM]
    assert len(wanted) >= 2
    return event, len(wanted)


async def test_switching_on_makes_the_tasks_for_existing_items_once(db_session):
    admin = await make_user(db_session, role="admin")
    _, wanted = await owned_dated_items(db_session, admin)
    assert await event_task_count(db_session) == 0  # switch OFF: nothing yet
    assert (await task_sweep.sweep(db_session, NOW))["tasks_made"] == 0 and await event_task_count(db_session) == 0
    await config.save(db_session, admin, approval_chain=None, tasks_enabled=True, now=NOW)
    assert await event_task_count(db_session) == wanted
    await config.save(db_session, admin, approval_chain=None, tasks_enabled=True, now=NOW)  # ON -> ON: nothing new
    assert (await task_sweep.sweep(db_session, NOW))["tasks_made"] == 0 and await event_task_count(db_session) == wanted


async def test_the_sweep_picks_up_an_item_given_an_owner_without_the_sync(db_session):
    admin = await make_user(db_session, role="admin")
    event, wanted = await owned_dated_items(db_session, admin)
    await config.save(db_session, admin, approval_chain=None, tasks_enabled=True, now=NOW)
    assert await event_task_count(db_session) == wanted
    extra = next(i for i in await checklist.items(db_session, event.id) if (i.owner_id is None or i.due_date is None) and i.status not in v.CLOSED_ITEM)
    extra.owner_id, extra.due_date = admin, date.today() + timedelta(days=5)  # changed some other way (no sync call)
    await db_session.commit()
    assert (await task_sweep.sweep(db_session, NOW))["tasks_made"] == 1 and await event_task_count(db_session) == wanted + 1
