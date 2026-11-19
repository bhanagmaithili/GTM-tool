"""Who takes someone out of a sequence, or moves them to another (R3.2, Rakesh 20 Nov 2026): whoever added them. Not anyone else who works the account.

Before, the prospect's or account's AE or SDR could take out someone a teammate had added. Now it is the person who added them, the rep that campaign sends
as (a campaign started for a rep by an admin, or by itself on assignment, is still theirs to stop), or an admin. Anyone else adds the person to a sequence of
their own instead: an AE and an SDR can each run one (migration 339), past a blocker with a reason where they may override it. Pausing, skipping a step and
the rest keep their own rule (actions.enrollment_for).
"""
from __future__ import annotations

import uuid
from collections.abc import Collection

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.sequences.models import EnrollmentRecord
from gtm.platform.auth import Actor
from gtm.platform.identity import UserRecord

OWN = "You can add them to a sequence of your own."


def may_remove(actor: Actor, enrollment: EnrollmentRecord) -> bool:
    return actor.is_admin or actor.user_id in (enrollment.enrolled_by, enrollment.sender_id)


def words(adder: str | None, sender: str | None) -> str:
    """Why this person can't take them out, naming who can."""
    who = [f"{adder}, who added them" if adder else "whoever added them"]
    if sender and sender != adder:
        who.append(f"{sender}, who sends it")
    return f"Only {', '.join(who)}, or an admin, takes them out of this sequence. {OWN}"


async def refusals(session: AsyncSession, enrollments: Collection[EnrollmentRecord]) -> dict[uuid.UUID, str]:
    """The refusal for each of these enrollments, by its id, with the names looked up once."""
    ids = {one for e in enrollments for one in (e.enrolled_by, e.sender_id) if one}
    names = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(ids)))).all()) if ids else {}
    return {e.id: words(names.get(e.enrolled_by), names.get(e.sender_id)) for e in enrollments}
