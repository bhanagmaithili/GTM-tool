"""When an account changes hands, the open tasks the last owner had on it go to the new one (spec 53.4).

Sequence steps already move with their prospects (``sequences.engine.follow_owner_change``). This moves the rest: tasks on
the account itself, and on its prospects that no longer point at the last owner. A prospect deliberately kept on its own
SDR keeps that SDR's tasks. Nothing that's done or dismissed moves.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import and_, column, func, or_, select, table, update
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.tasks.repo import tasks

_contacts = table("contacts", column("id", UUID), column("company_id", UUID), column("sdr_id", UUID), column("assigned_to_id", UUID))
ACCOUNT_TASKS = ("company", "account")


async def follow_account_owner(
    session: AsyncSession, company_id: uuid.UUID, previous: uuid.UUID | None, new: uuid.UUID | None, now: datetime, *, by_prospect: bool = True,
) -> int:  # fmt: skip
    """Moves ``previous``'s open tasks on the account to ``new``. ``by_prospect`` False (Partnerships, whose owners aren't on
    prospects) moves those on every prospect there. Unassigning leaves things where they are. Caller commits."""
    if not previous or not new or previous == new:
        return 0
    prospects = select(_contacts.c.id).where(_contacts.c.company_id == company_id)
    if by_prospect:
        prospects = prospects.where(func.coalesce(_contacts.c.sdr_id, _contacts.c.assigned_to_id).is_distinct_from(previous))
    on_account = or_(and_(tasks.c.entity_type.in_(ACCOUNT_TASKS), tasks.c.entity_id == company_id), and_(tasks.c.entity_type == "contact", tasks.c.entity_id.in_(prospects)))
    moved = await session.execute(
        update(tasks)
        .where(tasks.c.status == "open", tasks.c.assigned_to_id == previous, tasks.c.enrollment_id.is_(None), tasks.c.source.is_distinct_from("cadence"), on_account)
        .values(assigned_to_id=new, updated_at=now)
        .execution_options(synchronize_session=False)
    )
    return moved.rowcount or 0
