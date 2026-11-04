"""A matched signal is a nudge in My day for the account's AE and SDR (Rakesh, 4 Nov), as well as an Engage on LinkedIn item.

One open task per account: a task on an account is in My day for both its AE and SDR. While one is open, later signals add to the
account's timeline rather than another task; once someone closes it, the next signal makes a new one. A profile view is too weak to
ask anyone to act.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.intent.models import IntentSignalRecord
from gtm.modules.linkedin_watch.salesnav_items import ENGAGEABLE
from gtm.modules.tasks.repo import tasks

SOURCE = "signals"
KEY = "signal"
QUIET = {"profile_view"}


def of(signal: IntentSignalRecord) -> dict:
    return {"signal_id": signal.id, "signal_type": signal.type, "person": signal.person, "detail": signal.detail, "strength": signal.strength}


async def nudge(
    session: AsyncSession, account_id: uuid.UUID, *, signal_id: uuid.UUID, signal_type: str | None, person: str | None, detail: str | None, strength: str | None, now: datetime,
) -> bool:  # fmt: skip
    """The account's signal nudge in My day, unless one's open already. True when one was made."""
    if (signal_type or "") in QUIET:
        return False
    account = await session.get(AccountRecord, account_id)
    owner = (account.assigned_to_id or account.sdr_id) if account is not None and account.deleted_at is None else None
    if owner is None:
        return False
    if await session.scalar(select(tasks.c.id).where(tasks.c.system_key.like(f"{KEY}:{account_id}:%"), tasks.c.status == "open").limit(1)):
        return False
    who = person or "Someone"
    did = ENGAGEABLE[signal_type][0] if signal_type in ENGAGEABLE else f"showed a {(signal_type or 'signal').replace('_', ' ')} signal"
    await session.execute(tasks.insert().values(
        id=uuid.uuid4(), entity_type="company", entity_id=account_id, task_type="system", title=f"{who} at {account.name} {did}. Reach out while it's fresh."[:500],
        description=(detail or "")[:2000] or None, status="open", priority="high" if strength == "strong" else "medium", source=SOURCE, recommended_action=None,
        system_key=f"{KEY}:{account_id}:{signal_id}", due_at=now, assigned_to_id=owner, created_at=now, updated_at=now,
    ))  # fmt: skip
    return True
