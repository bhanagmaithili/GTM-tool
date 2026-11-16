"""The "Event accounts are waiting for review" alert (rule ``event_accounts_review``): in the bell only, to the people who may approve.

Who is told is read from the approve capability (personal grants and admin-level roles), never from names. One alert per event per day while rows wait;
when none are waiting any more, the unread alert for that event is marked read. It tells and nothing else: no email, no chat, no change to any row.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, String, column, func, select, table, update
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.alerts.schemas import Alert
from gtm.modules.events import accounts_review_state as review
from gtm.modules.events.accounts_models import EventAccountRecord as EA
from gtm.modules.events.models import EventRecord
from gtm.platform import workspace
from gtm.platform.identity import UserRecord, capabilities_for

KIND = "event_accounts_review"
_notes = table("notifications", column("id", UUID), column("type", String), column("action_payload", JSONB), column("read_at", DateTime))  # the bell's table; gtm never imports the legacy app


async def approvers(session: AsyncSession) -> list[uuid.UUID]:
    """Active people who hold the approve capability: a personal grant, a role that has it, or an admin-level role."""
    people = (await session.execute(select(UserRecord.id, UserRecord.role).where(UserRecord.is_active.is_(True)).order_by(UserRecord.id))).all()
    return [p.id for p in people if review.APPROVE in await capabilities_for(session, p.role, p.id)]


async def waiting_counts(session: AsyncSession) -> dict[uuid.UUID, int]:
    rows = (await session.execute(select(EA.event_id, func.count()).where(EA.review_state == review.PENDING, workspace.mine(EA.workspace, session)).group_by(EA.event_id))).all()
    return {event_id: int(n) for event_id, n in rows}


async def clear_resolved(session: AsyncSession, waiting: dict[uuid.UUID, int], now: datetime) -> int:
    """Mark the unread alerts of events with nothing waiting as read."""
    unread = (await session.execute(select(_notes.c.id, _notes.c.action_payload).where(_notes.c.type == KIND, _notes.c.read_at.is_(None)))).all()
    still = {str(e) for e in waiting}
    done = [row.id for row in unread if str((row.action_payload or {}).get("event_id")) not in still]
    if done:
        await session.execute(update(_notes).where(_notes.c.id.in_(done)).values(read_at=now.replace(tzinfo=None)))
    return len(done)


async def event_accounts_review(run: Any, s: dict[str, Any]) -> list[Alert]:
    from gtm.modules.alerts.evaluate import _ids, _to  # the rule runner's own helpers

    session = run.session
    waiting = await waiting_counts(session)
    await clear_resolved(session, waiting, run.now)
    if not waiting:
        return []
    events = {e.id: e for e in (await session.scalars(select(EventRecord).where(EventRecord.id.in_(list(waiting))))).all()}
    who = _to(run, [*await approvers(session), *_ids(s.get("notify"))])
    day = run.now.date().isoformat()
    out: list[Alert] = []
    for event_id, n in waiting.items():
        event = events.get(event_id)
        if event is None:
            continue
        title = f"{event.name}: {n} account{'' if n == 1 else 's'} waiting for your review"
        body = f"{n} imported account{' is' if n == 1 else 's are'} waiting for an approver before {'it joins' if n == 1 else 'they join'} {event.name}'s list. Open the event's Accounts tab to approve or ignore."
        out += [Alert(user, KIND, title, body, f"alert:{KIND}:{event_id}:{day}", {"url": f"/events/{event_id}?tab=accounts", "event_id": str(event_id), "count": n}) for user in who]
    return out
