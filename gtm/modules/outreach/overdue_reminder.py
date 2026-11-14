"""Remind a rep of the follow-ups that waited so long for their approval that they stopped holding room (capacity.ROOM_DAYS).

One open task on the rep's My day in each workspace they have such follow-ups in, its title carrying the count, opening the Overdue section of Review & send.
The count is kept current, and the task closes by itself when none are left (approved, sent, or the people taken out). Nothing is sent, skipped or ended here.
A rep who marks it done or dismisses it while some remain isn't asked again that day (the day of their own work zone, the workspace's when they have set none): it comes back on a later day only if some are still overdue."""
from __future__ import annotations

import logging
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.me import work_zone
from gtm.modules.outreach import capacity, fit_hold, system_tasks
from gtm.modules.outreach.system_tasks import tasks
from gtm.modules.outreach.vocabulary import TASK_SOURCE
from gtm.modules.sequences import engine
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord, SequenceRecord

log = logging.getLogger(__name__)
ACTION = "overdue_followups"  # the task's recommended_action
LINK = "/review-send#review-overdue-section"
CLEARED = "cleared"  # in a closed task's payload: it closed because none were left, not by the rep's hand
_e = EnrollmentRecord


def title_for(count: int) -> str:
    return f"{count:,} {'follow-up is' if count == 1 else 'follow-ups are'} overdue and waiting for your approval"


def _body() -> str:
    return (f"These drafts have waited more than {capacity.ROOM_DAYS} days for your approval, so they no longer hold back new people. "
            "They are in the Overdue section of Review & send and still go out when you approve them, ahead of first emails. Nothing is sent, skipped or ended for you.")  # fmt: skip


def _key(workspace: str, rep: uuid.UUID) -> str:
    return f"{ACTION}:{workspace}:{rep}"


async def counts(session: AsyncSession, start: datetime, only: set[uuid.UUID] | None = None) -> dict[tuple[uuid.UUID, str], int]:
    """Every rep's overdue follow-ups that no longer hold room, by workspace: the ones the Overdue section of Review & send lists. A draft that can't go
    (a Not a fit account, a rejected person: fit_hold) sits under Needs you there, so it isn't counted here. Two reads, however many reps. ``only`` limits it to those reps."""
    rows = (await session.execute(
        select(_e.sender_id, _e.workspace, _e.id).select_from(RunRecord).join(_e, _e.id == RunRecord.enrollment_id).join(SequenceRecord, SequenceRecord.id == _e.sequence_id)
        .where(_e.sender_id.is_not(None), *capacity.followups_due(start), capacity.lapsed(start), *((_e.sender_id.in_(only),) if only is not None else ()))
    )).all()  # fmt: skip
    held = await fit_hold.notes_for(session, {enrollment for _rep, _workspace, enrollment in rows})
    found: dict[tuple[uuid.UUID, str], int] = {}
    for rep, workspace, enrollment in rows:
        if enrollment not in held:
            found[(rep, workspace)] = found.get((rep, workspace), 0) + 1
    return found


async def sweep(session: AsyncSession, now: datetime) -> int:
    """Raise, recount or close each rep's reminder. Returns how many tasks changed, and writes nothing when none did. Never raises: the minute's other work goes on."""
    try:
        async with session.begin_nested():
            changed = await _sweep(session, now)
    except Exception:  # noqa: BLE001
        log.exception("couldn't keep the overdue follow-up reminders")
        return 0
    if changed:
        await session.commit()
    return changed


async def _sweep(session: AsyncSession, now: datetime) -> int:
    conf = await engine.settings(session)
    zones = await work_zone.all_set(session)
    # Each rep's day is the one in their work zone, the workspace's when they have set none. Reps are grouped by where that day started: one count per distinct start.
    workspace_start, _end = capacity.day_bounds(conf, now)
    starts = {rep: capacity.day_bounds(conf, now, zone)[0] for rep, zone in zones.items()}
    found: dict[tuple[uuid.UUID, str], int] = {}
    for start in {workspace_start, *starts.values()}:
        mine = {rep for rep, theirs in starts.items() if theirs == start}
        if start == workspace_start:
            found.update({key: count for key, count in (await counts(session, start)).items() if starts.get(key[0], workspace_start) == start})
        else:
            found.update(await counts(session, start, mine))
    ours = (await session.execute(
        select(tasks.c.id, tasks.c.system_key, tasks.c.status, tasks.c.title, tasks.c.action_payload, tasks.c.entity_id, tasks.c.completed_at)
        .where(tasks.c.recommended_action == ACTION, tasks.c.source == TASK_SOURCE, or_(tasks.c.status == "open", tasks.c.completed_at >= min({workspace_start, *starts.values()})))
    )).all()  # fmt: skip
    still_open = {row.system_key: row for row in ours if row.status == "open"}
    # Closed today by the rep's own hand: their answer stands for the day.
    put_away = {row.system_key for row in ours if row.status != "open" and row.completed_at >= starts.get(row.entity_id, workspace_start) and not (row.action_payload or {}).get(CLEARED)}
    changed = 0
    wanted: set[str] = set()
    for (rep, workspace), count in found.items():
        key, title, payload = _key(workspace, rep), title_for(count), _payload(count)
        wanted.add(key)
        if (task := still_open.get(key)) is not None:
            if task.title != title:
                await session.execute(update(tasks).where(tasks.c.id == task.id, tasks.c.status == "open").values(title=title, action_payload=payload, updated_at=now))
                changed += 1
        elif key not in put_away:
            made = await system_tasks.add(session, action=ACTION, title=title, description=_body(), entity_type="user", entity_id=rep, assigned_to=rep, payload=payload, system_key=key, now=now, of=workspace)
            changed += made is not None
    for key, task in still_open.items():
        if key not in wanted:
            await session.execute(update(tasks).where(tasks.c.id == task.id, tasks.c.status == "open").values(status="completed", completed_at=now, updated_at=now, action_payload={**_payload(0), CLEARED: True}))
            changed += 1
    return changed


def _payload(count: int) -> dict[str, Any]:
    return {"count": count, "link": LINK}
