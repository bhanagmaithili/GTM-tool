"""D38-2: 30 days before an approved fact's end date, one task asks the account owner to renew it (or let it lapse).

Off unless the Marketing settings blob has {"fact_expiry_tasks": {"on": true}} (no migration). It only makes its own task row, once per fact and end date: a changed end date earns a new task, a
finished or dismissed one is never remade. The owner is the account's owner; with no active owner the facts keeper gets it, and with nobody it stays unassigned for the "Needs a person" queue.
An expired fact is already left out of every run by service.usable(); this only warns first. Nothing is sent.
"""
from __future__ import annotations

import logging
import uuid
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.client_facts.models import ClientFactRecord as Fact
from gtm.modules.content import chains, roles
from gtm.modules.marketing.tables import companies
from gtm.modules.sourcing.settings import load as load_settings
from gtm.modules.tasks.repo import tasks
from gtm.platform import workspace
from gtm.platform.identity import UserRecord

log = logging.getLogger(__name__)
TASK_SOURCE = "fact_expiry"
KEY = "fact_expiry_tasks"
LEAD_DAYS = 30


def task_key(fact: Fact) -> str:
    return f"{TASK_SOURCE}:{fact.id}:{fact.expires_on.isoformat()}"


async def enabled(session: AsyncSession) -> bool:
    return bool(((await load_settings(session)).event_sweeps or {}).get(KEY, {}).get("on"))


async def _active(session: AsyncSession, user_id: uuid.UUID | None) -> uuid.UUID | None:
    user = await session.get(UserRecord, user_id) if user_id else None
    return user.id if user is not None and user.is_active else None


async def make_tasks(session: AsyncSession, now: datetime) -> int:
    """Make the tasks that are due. Returns how many were made; the caller commits. Safe to run every tick."""
    today: date = now.date()
    facts = (await session.scalars(select(Fact).where(Fact.status == "approved", Fact.account_id.is_not(None), Fact.expires_on.is_not(None), Fact.expires_on >= today, Fact.expires_on <= today + timedelta(days=LEAD_DAYS)))).all()
    made = 0
    for fact in facts:
        key = task_key(fact)
        if await session.scalar(select(tasks.c.id).where(tasks.c.system_key == key).limit(1)) is not None:
            continue
        owner = await _active(session, await roles.resolve(session, "account_owner", account_id=fact.account_id))
        keeper = None if owner else await _active(session, await roles.resolve(session, "keeper", holders=await chains.holders(session)))
        who = owner or keeper
        name = await session.scalar(select(companies.c.name).where(companies.c.id == fact.account_id)) or "this customer"
        task_id = uuid.uuid4()
        body = (f"The approved number \"{fact.claim}\" ({name}) ends on {fact.expires_on:%d %b %Y}. After that date it is left out of every draft. "
                "Open the fact in Approved facts: extend the end date (it goes back to draft for approval) or let it lapse. Nothing is sent." + ("" if who else "\n\nNobody owns this account and no facts keeper is named: an admin hands this task to someone."))
        await session.execute(tasks.insert().values(
            id=task_id, entity_type="company", entity_id=fact.account_id, task_type="manual", title=f"Renew or retire a customer number: {name}"[:500], description=body, status="open", priority="medium",
            source=TASK_SOURCE, system_key=key, due_at=datetime.combine(fact.expires_on - timedelta(days=LEAD_DAYS), datetime.min.time()) if fact.expires_on - timedelta(days=LEAD_DAYS) > today else now,
            assigned_to_id=who, created_at=now, updated_at=now, workspace=workspace.SALES if owner else workspace.MARKETING,
            action_payload=None if who else {"owner_role": "to_assign", "source": TASK_SOURCE}))  # fmt: skip
        made += 1
    return made


async def sweep(session: AsyncSession, now: datetime) -> int:
    """From the tick. Handles its own errors so nothing after it is held up."""
    try:
        if not await enabled(session):
            return 0
        async with session.begin_nested():
            return await make_tasks(session, now)
    except Exception:  # noqa: BLE001
        log.exception("fact expiry reminder failed")
        return 0
