"""The morning message: one bell and one My day task for the Head of Sales when something needs an owner. Off until an admin turns the switch on (Settings → Notifications)."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.dealcycle import store, tell
from gtm.modules.notifications import events
from gtm.modules.ownershiphealth import query
from gtm.modules.ownershiphealth.schemas import HealthCounts
from gtm.modules.tasks.repo import tasks
from gtm.platform.identity import UserRecord

SOURCE = "ownership_health"
HOUR = 15  # UTC, the morning in the US; the minute loop only runs this in the first minutes of that hour


def message(counts: HealthCounts) -> str:
    parts = [f"{counts.accounts} {'account needs' if counts.accounts == 1 else 'accounts need'} an owner, an AE or an SDR"] if counts.accounts else []
    if counts.deals:
        parts.append(f"{counts.deals} open {'deal differs' if counts.deals == 1 else 'deals differ'} from {'its' if counts.deals == 1 else 'their'} account's owner")
    return "Ownership health: " + ", ".join(parts)


async def _head_of_sales(session: AsyncSession) -> list[uuid.UUID]:
    email = (await store.settings_of(session)).john_email
    john = await session.scalar(select(UserRecord.id).where(UserRecord.email == email).limit(1)) if email else None
    return [john] if john else list((await session.scalars(select(UserRecord.id).where(UserRecord.role == "sales_head", UserRecord.is_active.is_(True)))).all())


async def tick(session: AsyncSession, now: datetime) -> int:
    """How many people were told. Nothing at all while the switch is off, and nothing on a day with nothing to flag."""
    if now.hour != HOUR or now.minute >= 5 or not (await store.settings_of(session)).ownership_flag_on:
        return 0
    today = now.date().isoformat()
    counts = (await query.build(session)).counts
    told = 0
    for person in await _head_of_sales(session):
        # Yesterday's task has done its job whether or not today has one.
        await session.execute(update(tasks).where(tasks.c.source == SOURCE, tasks.c.assigned_to_id == person, tasks.c.status == "open", tasks.c.system_key != f"{SOURCE}:{today}").values(status="completed", completed_at=now, updated_at=now))
        await tell.clear_bells(session, f"{SOURCE}:", now, keep_ending=today)
        if not counts.accounts and not counts.deals:
            continue
        text = message(counts)
        if await session.scalar(select(tasks.c.id).where(tasks.c.source == SOURCE, tasks.c.system_key == f"{SOURCE}:{today}", tasks.c.assigned_to_id == person).limit(1)) is None:
            await session.execute(tasks.insert().values(
                id=uuid.uuid4(), entity_type="user", entity_id=person, task_type="todo", title=text[:500], description=f"Open the list: {events.crm_url('/ownership-health')}", status="open", priority="medium",
                source=SOURCE, system_key=f"{SOURCE}:{today}", due_at=now, assigned_to_id=person, created_at=now, updated_at=now, workspace="sales",
            ))  # fmt: skip
        told += await tell.bell(session, person, "ownership_health", "Ownership health", f"{text}. Open /ownership-health to see who and where.", None, now, dedupe=f"{SOURCE}:{today}", url="/ownership-health")
    await session.commit()
    return told
