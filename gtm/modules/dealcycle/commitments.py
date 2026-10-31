"""Who said they'd do what by when (spec 33.5). Beacon's become tasks. A prospect's get a reminder draft ready on the day."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.dealcycle import singles
from gtm.modules.dealcycle.models import CommitmentRecord
from gtm.modules.dealcycle.vocabulary import BEACON, DROPPED, OPEN, PROSPECT
from gtm.modules.deals.models import DealRecord
from gtm.modules.outreach import system_tasks
from gtm.modules.prospects.models import ProspectRecord
from gtm.platform.errors import NotFound, Unprocessable
from gtm.platform.identity import UserRecord

_c = CommitmentRecord
REMINDER_KEY = "deal.reminder_prospect"
STATUSES = (OPEN, "done", DROPPED)


def _when(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.astimezone().replace(tzinfo=None) if parsed.tzinfo else parsed


async def _owner_user(session: AsyncSession, deal: DealRecord, item: dict[str, Any]) -> uuid.UUID | None:
    email = str(item.get("owner_email") or "").strip().lower()
    if email:
        found = await session.scalar(select(UserRecord.id).where(UserRecord.email == email).limit(1))
        if found:
            return found
    return deal.assigned_to_id or deal.sdr_id


async def _owner_contact(session: AsyncSession, deal: DealRecord, item: dict[str, Any]) -> uuid.UUID | None:
    if item.get("owner_contact_id"):
        try:
            return uuid.UUID(str(item["owner_contact_id"]))
        except ValueError:
            pass
    email = str(item.get("owner_email") or "").strip().lower()
    if not email:
        return None
    return await session.scalar(select(ProspectRecord.id).where(ProspectRecord.email == email, ProspectRecord.company_id == deal.company_id).limit(1))


async def take_in(session: AsyncSession, deal: DealRecord, raw: Any, request: dict[str, Any], now: datetime) -> int:
    existing = {(row.owner_side, row.text.strip().lower()) for row in (await session.scalars(select(_c).where(_c.deal_id == deal.id))).all()}
    source = f"meeting:{request['meeting_id']}" if request.get("meeting_id") else f"{request.get('event') or 'run'}"
    made = 0
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "").strip()
        side = item.get("owner_side")
        if not text or side not in (BEACON, PROSPECT) or (side, text.lower()) in existing:
            continue
        existing.add((side, text.lower()))
        row = _c(id=uuid.uuid4(), deal_id=deal.id, owner_side=side, text=text, due_at=_when(item.get("due_at")), source=str(item.get("source") or source), status=OPEN, created_at=now, updated_at=now)
        if side == BEACON:
            row.user_id = await _owner_user(session, deal, item)
        else:
            row.owner_contact_id = await _owner_contact(session, deal, item)
        session.add(row)
        await session.flush()
        if side == BEACON and row.user_id:
            row.task_id = await system_tasks.add(
                session, action="deal_commitment", title=text, description=f"You said this on {deal.name}.", entity_type="deal", entity_id=deal.id, assigned_to=row.user_id,
                payload={"commitment_id": str(row.id)}, system_key=f"commitment:{row.id}", now=now, due_at=row.due_at,
            )  # fmt: skip
        made += 1
    return made


async def write_due_reminders(session: AsyncSession, now: datetime) -> int:
    """A prospect's "remind me" comes due: ask for the reminder draft, once. Without a working agent slot it waits."""
    rows = (await session.scalars(select(_c).where(_c.owner_side == PROSPECT, _c.status == OPEN, _c.reminder_draft_id.is_(None), _c.due_at.is_not(None), _c.due_at <= now + timedelta(hours=12)).limit(50))).all()
    queued = 0
    for row in rows:
        deal = await session.get(DealRecord, row.deal_id)
        if deal is None or deal.deleted_at is not None:
            continue
        contact = await session.get(ProspectRecord, row.owner_contact_id) if row.owner_contact_id else None
        if await singles.already_writing(session, commitment_id=row.id):
            continue
        run = await singles.queue(session, deal, REMINDER_KEY, now, extra={"commitment_id": str(row.id), "to": [contact.email] if contact is not None and contact.email else []}, instruction=f"They said: {row.text}")
        queued += 1 if run is not None else 0
    return queued


async def reminder_written(session: AsyncSession, commitment_id: uuid.UUID, draft_id: uuid.UUID, now: datetime) -> None:
    row = await session.get(_c, commitment_id)
    if row is not None:
        row.reminder_draft_id, row.updated_at = draft_id, now


async def set_status(session: AsyncSession, commitment_id: uuid.UUID, status: str, now: datetime) -> CommitmentRecord:
    if status not in STATUSES:
        raise Unprocessable("That isn't a status a commitment can have.")
    row = await session.get(_c, commitment_id)
    if row is None:
        raise NotFound("That commitment isn't there any more.")
    row.status, row.updated_at = status, now
    if row.task_id and status != OPEN:
        await system_tasks.close(session, now=now, status="completed" if status == "done" else "dismissed", task_id=row.task_id)
    return row
