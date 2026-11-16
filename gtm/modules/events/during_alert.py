"""The "A hot event lead has had no follow-up" alert (rule ``event_hot_lead``): in the bell only, to the person who captured the lead.

A lead rated hot at the booth, with no end status and no follow-up (no demo scheduled, no meeting on its account since the capture) this many days after it was captured (two by default).
One alert per lead, ever: the bell row's payload names the lead and any earlier row stops a second one, whoever it went to and whether or not it was read. Leads captured longer ago than
a week past the deadline are not told (switching the rule on doesn't announce an old backlog). It tells and nothing else: no email, no chat, no change to any lead.
"""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import Boolean, DateTime, String, column, func, select, table
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.alerts.schemas import Alert
from gtm.modules.events.during_models import EventLeadDetailRecord as D
from gtm.modules.events.models import EventRecord
from gtm.modules.intake.models import InboundLeadRecord as Lead

KIND = "event_hot_lead"
LOOKBACK = timedelta(days=7)
_notes = table(
    "notifications", column("type", String), column("action_payload", JSONB)
)  # the bell's table; gtm never imports the legacy app
_meetings = table(
    "meetings",
    column("company_id", UUID),
    column("status", String),
    column("scheduled_at", DateTime),
    column("created_at", DateTime),
    column("is_internal", Boolean),
)


async def _already_told(session: AsyncSession) -> set[str]:
    rows = (await session.execute(select(_notes.c.action_payload).where(_notes.c.type == KIND))).all()
    return {str((r.action_payload or {}).get("lead_id")) for r in rows}


async def _has_meeting(session: AsyncSession, account_id: uuid.UUID | None, since: Any) -> bool:
    """A meeting booked or held with the lead's company since the capture (booth meetings count: someone followed up)."""
    if account_id is None:
        return False
    found = await session.scalar(
        select(_meetings.c.company_id)
        .where(
            _meetings.c.company_id == account_id,
            _meetings.c.status != "cancelled",
            func.coalesce(_meetings.c.is_internal, False).is_(False),
            (_meetings.c.created_at >= since.replace(tzinfo=None))
            | (_meetings.c.scheduled_at >= since.replace(tzinfo=None)),
        )
        .limit(1)
    )
    return found is not None


async def event_hot_lead(run: Any, s: dict[str, Any]) -> list[Alert]:
    from gtm.modules.alerts.evaluate import _to  # the rule runner's own helper

    session = run.session
    after = timedelta(days=float(s.get("after_days", 2)))
    due, oldest = run.now - after, run.now - after - LOOKBACK
    rows = (
        await session.execute(
            select(
                D,
                Lead.first_name,
                Lead.last_name,
                Lead.email,
                Lead.company_name,
                Lead.assigned_to_id,
                Lead.account_id,
                EventRecord.name,
            )
            .join(Lead, Lead.id == D.lead_id)
            .join(EventRecord, EventRecord.id == D.event_id)
            .where(
                D.rating == "hot",
                D.end_status.is_(None),
                D.outcome.is_distinct_from("demo_scheduled"),
                D.captured_at <= due,
                D.captured_at > oldest,
            )
            .order_by(D.captured_at)
            .limit(300)
        )
    ).all()
    if not rows:
        return []
    told = await _already_told(session)
    out: list[Alert] = []
    for det, first, last, email, company, assigned_to, account_id, event_name in rows:
        if str(det.lead_id) in told or await _has_meeting(session, account_id, det.captured_at):
            continue
        who = _to(run, [det.captured_by_id, assigned_to])[:1]  # the capturer; their owner when the capturer has left
        if not who:
            continue
        name = " ".join(filter(None, [first, last])) or email or "A lead"
        days = int(after.total_seconds() // 86400)
        title = f"Hot lead from {event_name} has had no follow-up: {name}"
        body = (
            f"{name}{f' ({company})' if company else ''} was rated hot at {event_name} {days} day{'' if days == 1 else 's'} ago. There is no demo or meeting and the lead hasn't been ended. "
            "Open the lead to follow up, convert it to a deal or end it."
        )
        out.append(
            Alert(
                who[0],
                KIND,
                title,
                body,
                f"alert:{KIND}:{det.lead_id}",
                {
                    "url": f"/events/{det.event_id}?tab=leads",
                    "event_id": str(det.event_id),
                    "lead_id": str(det.lead_id),
                },
            )
        )
    return out
