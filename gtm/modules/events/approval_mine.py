"""Event approvals waiting on a person: the read both My day and the bell use, so a pending approval is never invisible to the one whose turn it is.

Read only. It decides nothing, writes nothing and sends nothing; ``approvals.current_approvers`` stays the one rule for whose turn it is. The bell part (``to_tell`` and
``answered_keys``) is what the hourly alert job turns into in-app notifications (never a push, never an email), once per approval, step and round, whether or not the
"An event approval is waiting" alert rule is switched on (that rule is the later reminder, after its hours; its own key is reused so nobody hears twice).
"""

from __future__ import annotations

import uuid
from typing import NamedTuple

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events import approvals
from gtm.modules.events.models import EventApprovalDecisionRecord, EventApprovalRecord, EventRecord

LIMIT = 200
MARK = "pending_approval"  # in the notification's payload: the rows this module made, the only ones it closes


class Waiting(NamedTuple):
    approval: EventApprovalRecord
    event_name: str
    people: list[uuid.UUID]


async def waiting(session: AsyncSession) -> list[Waiting]:
    """Every approval that is waiting now, with the people whose turn it is."""
    rows = (await session.execute(select(EventApprovalRecord, EventRecord.name).join(EventRecord, EventRecord.id == EventApprovalRecord.event_id)
                                  .where(EventApprovalRecord.status == approvals.WAITING).order_by(EventApprovalRecord.created_at).limit(LIMIT))).all()  # fmt: skip
    return [Waiting(row, name, await approvals.current_approvers(session, row)) for row, name in rows]


async def for_person(session: AsyncSession, user_id: uuid.UUID) -> list[tuple[EventApprovalRecord, str]]:
    """The approvals waiting on this person (their turn, or any of the unanswered steps in "all" mode)."""
    return [(w.approval, w.event_name) for w in await waiting(session) if user_id in w.people]


async def _rounds(session: AsyncSession, ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    """How many answers each approval has had: a request that comes back after "more information" is a new round, told again."""
    if not ids:
        return {}
    got = await session.execute(
        select(EventApprovalDecisionRecord.approval_id, func.count())
        .where(EventApprovalDecisionRecord.approval_id.in_(ids))
        .group_by(EventApprovalDecisionRecord.approval_id)
    )
    return {i: n for i, n in got.all()}


def key_of(approval_id: uuid.UUID, step: int, round_: int) -> str:
    return f"approval_pending:{approval_id}:{step}:{round_}"


MARKETING = "marketing"
OLD_RULE_KEY = "alert:approval_waiting:{id}:{step}"  # the alert rule's own key: someone it already told (in the workspace its job ran in) is not told a second time there


async def to_tell(session: AsyncSession) -> list[tuple[uuid.UUID, Waiting, str, str]]:
    """(person, approval, dedup key, workspace) for everyone whose turn it is now. Events are worked in Marketing, so every one is on the Marketing bell; it is also on the bell of
    the workspace the event itself belongs to (Sales for most), because that is where the person may be looking."""
    found = await waiting(session)
    rounds = await _rounds(session, [w.approval.id for w in found])
    out = []
    for w in found:
        base = key_of(w.approval.id, w.approval.step, rounds.get(w.approval.id, 0))
        own = w.approval.workspace or "sales"
        for user in w.people:
            out.append((user, w, base, own))
            if own != MARKETING:
                out.append((user, w, f"{base}:{MARKETING}", MARKETING))
    return out


async def live_keys(session: AsyncSession) -> set[tuple[uuid.UUID, str]]:
    """(person, key) of what is still waiting on them: a bell row of ours that is not in this set has been answered, moved on or withdrawn, and closes."""
    return {(user, key) for user, _, key, _ in await to_tell(session)}
