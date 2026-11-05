"""Hourly. When something happens on an account a person has decided about, ask them with a task: their answer is final, and nothing here changes their decision.

Also, a new deal's owners fill an account's empty AE and SDR, and never replace one that's there.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import String, column, func, or_, select, table, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import handover
from gtm.modules.accounts.lifecycle import BOOKED_MEETING, NOT_OPEN, deals, external, meetings
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.accounts.vocabulary import DECISION_STATUSES, REVIEW_STATUS_ACTION, STATUS_LABELS
from gtm.modules.deals import owners
from gtm.modules.outreach.vocabulary import TASK_SOURCE
from gtm.platform.identity import UserRecord

# Only what happens from here on. What had already happened waits on Rakesh, as raising it is a one-time write of its own.
FROM = datetime(2026, 11, 3)
ANNIE = "annie@beacon.li"
_KEY = "account-decision"
_INTERESTED = ("interest", "lead_interested")
_a = table("activities", column("id", UUID), column("contact_id", UUID), column("created_at"), column("metadata", JSONB))
_c = table("contacts", column("id", UUID), column("company_id", UUID))
_tasks = table("tasks", column("id", UUID), column("system_key", String), column("status", String), column("entity_id", UUID))
_WORDS = {
    "deal": "A deal opened on {name}, which is marked {status}. Change its status?",
    "meeting": "A meeting was booked with {name}, which is marked {status}. Change its status?",
    "reply": "Someone at {name} replied positively, and it's marked {status}. Change its status?",
}


async def _events(session: AsyncSession, now: datetime) -> list[tuple[str, uuid.UUID, uuid.UUID]]:
    """What's happened: kind, what it was, and whose account. Strongest first, as an account only gets one task at a time."""
    d, m = deals.c, meetings.c
    found = [("deal", row.id, row.company_id) for row in await session.execute(
        select(d.id, d.company_id).where(d.deleted_at.is_(None), d.stage.not_in(NOT_OPEN), d.company_id.is_not(None), d.created_at >= FROM).order_by(d.created_at)
    )]  # fmt: skip
    found += [("meeting", row.id, row.company_id) for row in await session.execute(
        select(m.id, func.coalesce(m.company_id, d.company_id).label("company_id")).select_from(meetings.outerjoin(deals, d.id == m.deal_id))
        .where(m.status == BOOKED_MEETING, m.scheduled_at > now, external(), m.created_at >= FROM, or_(m.company_id.is_not(None), d.company_id.is_not(None))).order_by(m.created_at)
    )]  # fmt: skip
    meta = _a.c.metadata
    positive = or_(meta["touch_outcome"].astext == "positive", meta["reply_class"].astext == "replied_positive", meta["event"].astext.in_(_INTERESTED), meta["event_type"].astext.in_(_INTERESTED))
    found += [("reply", row.id, row.company_id) for row in await session.execute(
        select(_a.c.id, _c.c.company_id).select_from(_a.join(_c, _c.c.id == _a.c.contact_id)).where(_a.c.created_at >= FROM, _c.c.company_id.is_not(None), positive).order_by(_a.c.created_at)
    )]  # fmt: skip
    return found


async def _raise_tasks(session: AsyncSession, now: datetime) -> int:
    events = await _events(session, now)
    if not events:
        return 0
    accounts = {row.id: row for row in (await session.execute(
        select(AccountRecord.id, AccountRecord.name, AccountRecord.account_status, AccountRecord.assigned_to_id, AccountRecord.sdr_id)
        .where(AccountRecord.id.in_({company for _kind, _event, company in events}), AccountRecord.deleted_at.is_(None), func.lower(AccountRecord.account_status).in_(DECISION_STATUSES))
    )).all()}  # fmt: skip
    if not accounts:
        return 0
    earlier = (await session.execute(select(_tasks.c.system_key, _tasks.c.status, _tasks.c.entity_id).where(_tasks.c.system_key.like(f"{_KEY}:%")))).all()
    asked = {row.system_key for row in earlier}
    waiting = {row.entity_id for row in earlier if row.status == "open"}
    annie = await session.scalar(select(UserRecord.id).where(UserRecord.email == ANNIE))
    raised = 0
    for kind, event, company in events:
        account = accounts.get(company)
        key = f"{_KEY}:{company}:{kind}:{event}"
        if account is None or key in asked or company in waiting:
            continue
        title = _WORDS[kind].format(name=account.name, status=STATUS_LABELS.get(account.account_status.lower(), account.account_status))
        await session.execute(
            text("INSERT INTO tasks (id, entity_type, entity_id, task_type, title, status, priority, source, recommended_action, system_key, due_at, assigned_to_id, created_at, updated_at) VALUES (:id, 'company', :entity, 'system', :title, 'open', 'medium', :source, :action, :key, :now, :owner, :now, :now)"),
            {"id": uuid.uuid4(), "entity": company, "title": title[:500], "source": TASK_SOURCE, "action": REVIEW_STATUS_ACTION, "key": key, "owner": account.assigned_to_id or account.sdr_id or annie, "now": now},
        )
        waiting.add(company)
        raised += 1
    return raised


async def _close_settled(session: AsyncSession, now: datetime) -> int:
    """Someone's changed the status themselves, so there's nothing left to ask."""
    t = _tasks.c
    rows = (await session.execute(
        select(t.id).select_from(_tasks.join(AccountRecord, AccountRecord.id == t.entity_id))
        .where(t.system_key.like(f"{_KEY}:%"), t.status == "open", or_(AccountRecord.account_status.is_(None), func.lower(AccountRecord.account_status).not_in(DECISION_STATUSES)))
    )).all()  # fmt: skip
    for row in rows:
        await session.execute(text("UPDATE tasks SET status = 'completed', completed_at = :now, updated_at = :now WHERE id = :id"), {"id": row.id, "now": now})
    return len(rows)


async def _fill_owners(session: AsyncSession, now: datetime) -> int:
    """An account with no AE or SDR takes the ones on a new open deal, the earliest first. One that's already there stays."""
    d = deals.c
    new_deals = (await session.execute(
        select(d.company_id, d.assigned_to_id, d.sdr_id).where(d.deleted_at.is_(None), d.stage.not_in(NOT_OPEN), d.company_id.is_not(None), d.created_at >= FROM, or_(d.assigned_to_id.is_not(None), d.sdr_id.is_not(None))).order_by(d.created_at)
    )).all()  # fmt: skip
    if not new_deals:
        return 0
    people = {row.id: row for row in (await session.execute(select(UserRecord.id, UserRecord.name, UserRecord.email).where(UserRecord.id.in_({who for row in new_deals for who in (row.assigned_to_id, row.sdr_id) if who})))).all()}
    filled = 0
    for row in new_deals:
        before = filled
        filled += await _fill(session, "UPDATE companies SET assigned_to_id = :who, assigned_rep = :name, assigned_rep_name = :name, assigned_rep_email = :email, updated_at = :now WHERE id = :company AND assigned_to_id IS NULL AND deleted_at IS NULL", row.company_id, people.get(row.assigned_to_id), now)
        filled += await _fill(session, "UPDATE companies SET sdr_id = :who, sdr_name = :name, sdr_email = :email, sdr_assigned_at = :now, updated_at = :now WHERE id = :company AND sdr_id IS NULL AND deleted_at IS NULL", row.company_id, people.get(row.sdr_id), now)
        if filled > before:
            # The account's other deals with nobody on them follow it (spec 45), and its prospects take its owners (Rakesh, 4 Nov).
            await owners.follow_account(session, row.company_id, now)
            await handover.align_prospects(session, row.company_id, now)
    return filled


async def _fill(session: AsyncSession, statement: str, company: uuid.UUID, person: Any | None, now: datetime) -> int:
    if person is None:
        return 0
    return (await session.execute(text(statement), {"company": company, "who": person.id, "name": person.name, "email": person.email, "now": now})).rowcount or 0


async def run(session: AsyncSession, now: datetime) -> dict[str, int]:
    return {"asked": await _raise_tasks(session, now), "settled": await _close_settled(session, now), "owners": await _fill_owners(session, now)}
