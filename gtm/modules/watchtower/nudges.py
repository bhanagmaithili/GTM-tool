"""A matched signal is a nudge in My day for the account's AE and SDR (Rakesh, 4 Nov), as well as an Engage on LinkedIn item. An
account only Partnerships works (no sales AE or SDR assigned) nudges its partner AE in Partnerships' My day instead (Rakesh, 5 Nov).

One open task per account: a task on an account is in My day for both its AE and SDR. While one is open, later signals add to the
account's timeline rather than another task; once someone closes it, the next signal makes a new one. A profile view is too weak to
ask anyone to act.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import column, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts.models import AccountRecord
from gtm.modules.intent.models import IntentSignalRecord
from gtm.modules.linkedin_watch.salesnav_items import ENGAGEABLE
from gtm.modules.outreach.vocabulary import TASK_SOURCE
from gtm.modules.tasks.repo import tasks
from gtm.modules.watchtower.vocabulary import PARTNER_SIGNAL_ACTION
from gtm.platform import workspace
from gtm.platform.identity import UserRecord

SOURCE = "signals"
KEY = "signal"
QUIET = {"profile_view"}
_partner = table("company_workspace", column("company_id", UUID), column("workspace"), column("ae_id", UUID))


def of(signal: IntentSignalRecord) -> dict:
    return {"signal_id": signal.id, "signal_type": signal.type, "person": signal.person, "detail": signal.detail, "strength": signal.strength}


async def active_owners(session: AsyncSession, account: AccountRecord) -> tuple[uuid.UUID | None, uuid.UUID | None]:
    """The account's AE and SDR, leaving out whoever has left (deactivated)."""
    wanted = {who for who in (account.assigned_to_id, account.sdr_id) if who}
    gone = set((await session.scalars(select(UserRecord.id).where(UserRecord.id.in_(wanted), UserRecord.is_active.is_(False))))) if wanted else set()
    return (account.assigned_to_id if account.assigned_to_id not in gone else None, account.sdr_id if account.sdr_id not in gone else None)


async def partner_owner(session: AsyncSession, account: AccountRecord) -> uuid.UUID | None:
    """The partner AE of an account only Partnerships works: no sales AE or SDR assigned. Not one who has left."""
    if account.assigned_to_id is not None or account.sdr_id is not None:
        return None
    ae = await session.scalar(select(_partner.c.ae_id).where(_partner.c.company_id == account.id, _partner.c.workspace == workspace.PARTNER))
    return ae if ae is not None and await session.scalar(select(UserRecord.is_active).where(UserRecord.id == ae)) else None


async def nudge(
    session: AsyncSession, account_id: uuid.UUID, *, signal_id: uuid.UUID, signal_type: str | None, person: str | None, detail: str | None, strength: str | None, now: datetime,
) -> bool:  # fmt: skip
    """The account's signal nudge in My day, unless one's open already. True when one was made."""
    if (signal_type or "") in QUIET:
        return False
    account = await session.get(AccountRecord, account_id)
    owner, side = None, workspace.SALES
    if account is not None and account.deleted_at is None:
        ae, sdr = await active_owners(session, account)
        owner = ae or sdr
        if owner is None and (owner := await partner_owner(session, account)) is not None:
            side = workspace.PARTNER
    if owner is None:
        return False
    if await session.scalar(select(tasks.c.id).where(tasks.c.system_key.like(f"{KEY}:{account_id}:%"), tasks.c.status == "open").limit(1)):
        return False
    did = ENGAGEABLE[signal_type][0] if signal_type in ENGAGEABLE else f"showed a {(signal_type or 'signal').replace('_', ' ')} signal"
    # An account-level alert (the company posted, or is hiring) has nobody to name (account_alerts.py).
    title = f"{person} at {account.name} {did}. Reach out while it's fresh." if person else f"{account.name} has news on LinkedIn. Reach out while it's fresh."
    await session.execute(tasks.insert().values(
        id=uuid.uuid4(), entity_type="company", entity_id=account_id, task_type="system", title=title[:500],
        description=(detail or "")[:2000] or None, status="open", priority="high" if strength == "strong" else "medium", recommended_action=PARTNER_SIGNAL_ACTION if side == workspace.PARTNER else None,
        source=TASK_SOURCE if side == workspace.PARTNER else SOURCE,
        system_key=f"{KEY}:{account_id}:{signal_id}", due_at=now, assigned_to_id=owner, workspace=side, created_at=now, updated_at=now,
    ))  # fmt: skip
    return True
