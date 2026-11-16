"""Monthly reminder (A6-3): on the 1st, one Marketing task asks the Review sites channel's owner to enter last month's Capterra, Gartner and G2 numbers.

One task per month: the system key makes every later sweep a no-op, even after the owner finishes or dismisses it. It only makes its own task row: nothing is sent.
The owner is the channel's chosen person (else its role's holder, if active Marketing). With nobody, the task stays unassigned with owner role "To assign", which the Control panel's "Needs a person" queue reads.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.marketing_plan import review_numbers as numbers
from gtm.modules.marketing_plan import roles
from gtm.modules.tasks.repo import tasks
from gtm.platform import workspace
from gtm.platform.identity import ADMIN_ROLES, UserRecord

log = logging.getLogger(__name__)
TASK_SOURCE = "review_numbers"
LINK = "/marketing-dashboard"


def task_key(month: str) -> str:
    return f"{TASK_SOURCE}:{month}"


async def _person(session: AsyncSession, user_id: uuid.UUID | None) -> uuid.UUID | None:
    user = await session.get(UserRecord, user_id) if user_id else None
    return user.id if user is not None and user.is_active and (user.role in workspace.MARKETING_ROLES or user.role in ADMIN_ROLES) else None


async def make_reminder(session: AsyncSession, now: datetime) -> bool:
    """Make this month's task if it isn't there. True when made; the caller commits. Safe to run every tick."""
    first = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    month = first.strftime("%Y-%m")
    key = task_key(month)
    if await session.scalar(select(tasks.c.id).where(tasks.c.system_key == key).limit(1)) is not None:
        return False
    channel = await numbers._channel(session)
    if channel is None:
        return False  # the plan has no Review sites channel: nobody to ask
    who = await _person(session, channel.owner_user_id) or await _person(session, await roles.resolve(session, channel.owner_role))
    last = (first - timedelta(days=1)).strftime("%B %Y")
    body = (f"Enter {last}'s numbers for each review site (G2, Capterra, Gartner Peer Insights): review count, average rating and new reviews that month. "
            "Use the card 'Enter this month's numbers' on the Marketing page. Nothing is sent." + ("" if who else "\n\nNo one owns the Review sites channel yet: an admin hands this task to someone."))
    task_id = uuid.uuid4()
    await session.execute(tasks.insert().values(
        id=task_id, entity_type="marketing", entity_id=task_id, task_type="manual", title=f"Enter the review-site numbers for {last}", description=body, status="open", priority="medium",
        source=TASK_SOURCE, system_key=key, due_at=first, assigned_to_id=who, program="be-found", channel=channel.name, created_at=now, updated_at=now,
        action_payload=None if who else {"program": "be-found", "channel": channel.name, "owner_role": "to_assign", "source": TASK_SOURCE}, workspace=workspace.MARKETING))  # fmt: skip
    return True


async def sweep(session: AsyncSession, now: datetime) -> int:
    """From the tick. Handles its own errors so nothing after it is held up."""
    try:
        async with session.begin_nested():
            return int(await make_reminder(session, now))
    except Exception:  # noqa: BLE001
        log.exception("review-site reminder failed")
        return 0
