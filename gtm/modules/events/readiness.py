"""E46-4: the event readiness check. Every day in an event's last three weeks the CRM reads what is still missing, keeps one report for the day, and gives each gap
to the event's owner as one task (only while the Event tasks switch is on). Nothing is sent.

The first report of an event is the transition into its pre-event window: that is when the "before event" audits are started (marketing_plan.audit_hooks.before_event), once.
A gap that is closed closes its task; a task a person ticked while the gap is still there is raised again the next day, as the checklist's own tasks are.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events import audit_call, checklist, config
from gtm.modules.events import logistics_tasks as lt
from gtm.modules.events import vocabulary as v
from gtm.modules.events.accounts_booth import _meetings
from gtm.modules.events.logistics_models import (
    EventBoothItemRecord,
    EventOnsiteCheckRecord,
    EventPromotionRecord,
    EventShipmentRecord,
    EventTravellerRecord,
)
from gtm.modules.events.models import EventRecord
from gtm.modules.events.readiness_models import EventReadinessReportRecord
from gtm.modules.outreach.system_tasks import tasks as task_table

logger = logging.getLogger(__name__)

WINDOW_DAYS = 21
BOOKED = ("Approved", "Confirmed")  # an event that is not yet agreed is not "getting ready"
KEY_PREFIX = "event_readiness"


def task_key(event_id: uuid.UUID, gap: str) -> str:
    return f"{KEY_PREFIX}:{event_id}:{gap}"


def in_window(event: EventRecord, today: date) -> bool:
    """Three weeks before the start up to the last day of the event, for an event that has been approved."""
    if event.date_start is None or event.status not in BOOKED:
        return False
    end = event.date_end or event.date_start
    return event.date_start - timedelta(days=WINDOW_DAYS) <= today <= end


async def gaps_of(session: AsyncSession, event: EventRecord, today: date) -> list[dict[str, str]]:
    """What is still missing, as {key, label, detail}. One entry per kind of gap, with a count in the detail."""
    out: list[dict[str, str]] = []
    soon = today + timedelta(days=7)
    items = [i for i in await checklist.items(session, event.id) if i.status not in v.CLOSED_ITEM]
    late = [i for i in items if i.due_date and i.due_date < today]
    if late:
        out.append(
            {
                "key": "checklist_overdue",
                "label": "Checklist items are overdue",
                "detail": f"{len(late)} open past their date, first: {late[0].label}",
            }
        )
    nobody = [i for i in items if i.owner_id is None and i.due_date and i.due_date <= soon]
    if nobody:
        out.append(
            {
                "key": "checklist_unowned",
                "label": "Checklist items due this week have no owner",
                "detail": f"{len(nobody)}, first: {nobody[0].label}",
            }
        )

    async def rows(model):
        return (await session.scalars(select(model).where(model.event_id == event.id))).all()

    off = frozenset(event.logistics_not_applicable or ())  # sections marked Not Applicable on the Logistics tab never show up as a gap
    if event.type in v.BOOTH_TYPES:
        travellers = [] if "travel" in off else await rows(EventTravellerRecord)
        if "travel" not in off and not travellers:
            out.append(
                {
                    "key": "no_travellers",
                    "label": "Nobody is named to travel",
                    "detail": "Add the people going on Logistics.",
                }
            )
        elif any(lt._traveller_open(t) for t in travellers):
            out.append(
                {
                    "key": "travel_open",
                    "label": "Travel is not all arranged",
                    "detail": f"{sum(lt._traveller_open(t) for t in travellers)} of {len(travellers)} travellers have items still pending",
                }
            )
        undecided = [] if "booth" in off else [b for b in await rows(EventBoothItemRecord) if b.status is None]
        if undecided:
            out.append(
                {
                    "key": "booth_undecided",
                    "label": "Booth items are undecided",
                    "detail": f"{len(undecided)} items have no decision, first: {undecided[0].name}",
                }
            )
        stuck = [
            s
            for s in ([] if "shipments" in off else await rows(EventShipmentRecord))
            if s.status not in lt.SHIPMENT_DONE and ((s.eta and s.eta <= soon) or (s.due_date and s.due_date < today))
        ]
        if stuck:
            out.append(
                {
                    "key": "shipments_late",
                    "label": "Shipments are not delivered and the date is close",
                    "detail": f"{len(stuck)} not delivered",
                }
            )
    promos = [] if "promotion" in off else [p for p in await rows(EventPromotionRecord) if p.status not in lt.PROMOTION_DONE]
    if promos:
        out.append(
            {
                "key": "promotion_open",
                "label": "Promotion is not finished",
                "detail": f"{len(promos)} promotion items still open",
            }
        )
    checks = [] if "onsite" in off else [c for c in await rows(EventOnsiteCheckRecord) if c.status == "pending"]
    if checks and event.date_start and event.date_start <= soon:
        out.append(
            {"key": "onsite_untested", "label": "On-site tests are not done", "detail": f"{len(checks)} tests pending"}
        )
    booked = await session.scalar(
        select(func.count())
        .select_from(_meetings)
        .where(_meetings.c.event_id == event.id, _meetings.c.status.is_distinct_from("cancelled"))
    )
    if not booked:
        out.append(
            {
                "key": "no_meetings",
                "label": "No meetings are booked with the accounts attending",
                "detail": "Nothing is tagged to this event yet.",
            }
        )
    return out


async def _start_audits(session: AsyncSession, event: EventRecord | None = None) -> list[str]:
    """Start the audits set to run before an event (marketing_plan.audit_hooks.before_event: starts nothing while audit runs are off, never sends). Skipped quietly where that module is not there yet."""
    try:
        from gtm.modules.marketing_plan import audit_hooks
    except ImportError:
        return []
    return list(await audit_hooks.before_event(session, audit_call.context_for(event)))


async def _tasks(
    session: AsyncSession, event: EventRecord, found: list[dict[str, str]], today: date, now: datetime
) -> None:
    """One open task per gap for the event's owner, due today (end of day in their zone); a closed gap closes its task."""
    keys = {task_key(event.id, g["key"]): g for g in found}
    prefix = f"{KEY_PREFIX}:{event.id}:%"
    for row in (
        await session.execute(
            select(task_table.c.id, task_table.c.system_key).where(
                task_table.c.system_key.like(prefix), task_table.c.status == "open"
            )
        )
    ).all():
        if row.system_key not in keys or event.owner_id is None:
            await session.execute(
                update(task_table)
                .where(task_table.c.id == row.id)
                .values(
                    status="completed",
                    completed_at=now,
                    updated_at=now,
                    system_key=row.system_key + checklist.CLOSED_BY_ITEM,
                )
            )
    if event.owner_id is None:
        return
    due_at = await checklist.due_at_for(session, event.owner_id, today)
    for key, gap in keys.items():
        if await session.scalar(
            select(task_table.c.id).where(task_table.c.system_key == key, task_table.c.status == "open").limit(1)
        ):
            continue
        await session.execute(task_table.insert().values(
            id=uuid.uuid4(), entity_type="event", entity_id=event.id, task_type="manual", title=f"{event.name}: {gap['label']}"[:500], description=gap["detail"], status="open", priority="high",
            source=checklist.TASK_SOURCE, recommended_action=None, action_payload={"event_id": str(event.id), "readiness": gap["key"]}, system_key=key, due_at=due_at, assigned_to_id=event.owner_id,
            created_at=now, updated_at=now, workspace=await checklist.task_workspace(session, event.owner_id, event.workspace),
        ))  # fmt: skip


async def run_for(session: AsyncSession, event: EventRecord, now: datetime) -> EventReadinessReportRecord | None:
    """Today's report for one event (made once a day; a repeat the same day does nothing). None when the event is not in its window. The caller commits."""
    today = now.replace(tzinfo=UTC).astimezone(await checklist.zone_for(session, event.owner_id)).date()
    if not in_window(event, today):
        return None
    done = await session.scalar(
        select(EventReadinessReportRecord).where(
            EventReadinessReportRecord.event_id == event.id, EventReadinessReportRecord.day == today
        )
    )
    if done is not None:
        return done
    first = (
        await session.scalar(
            select(EventReadinessReportRecord.id).where(EventReadinessReportRecord.event_id == event.id).limit(1)
        )
        is None
    )
    found = await gaps_of(session, event, today)
    report = EventReadinessReportRecord(
        id=uuid.uuid4(),
        event_id=event.id,
        day=today,
        ready=not found,
        days_to_go=(event.date_start - today).days,
        gaps=found,
        workspace=event.workspace,
        created_at=now,
    )
    session.add(report)
    await session.flush()
    if (await config.get(session))["tasks_enabled"]:
        await _tasks(session, event, found, today, now)
    if first:
        try:
            async with session.begin_nested():
                await _start_audits(session, event)
        except Exception:  # an audit that cannot start never stops the report
            logger.warning("before-event audits failed to start for %s", event.id, exc_info=True)
    return report


async def run_all(session: AsyncSession, now: datetime) -> dict[str, Any]:
    made = 0
    for event in (await session.scalars(select(EventRecord).where(EventRecord.status.in_(BOOKED)))).all():
        if await run_for(session, event, now) is not None:
            made += 1
    return {"events_checked": made}


async def latest(session: AsyncSession, event_id: uuid.UUID) -> EventReadinessReportRecord | None:
    return await session.scalar(
        select(EventReadinessReportRecord)
        .where(EventReadinessReportRecord.event_id == event_id)
        .order_by(EventReadinessReportRecord.day.desc())
        .limit(1)
    )


async def view(session: AsyncSession, event_id: uuid.UUID):
    """The latest report as the event page reads it, or None when the event has had none."""
    from gtm.modules.events.schemas import ReadinessGap, ReadinessView

    row = await latest(session, event_id)
    if row is None:
        return None
    return ReadinessView(
        day=row.day, days_to_go=row.days_to_go, ready=row.ready, gaps=[ReadinessGap(**g) for g in row.gaps or []]
    )
