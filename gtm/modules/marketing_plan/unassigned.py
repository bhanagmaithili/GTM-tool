"""The admin queue: items and channels whose owner or approver is a role no one has been chosen for yet (Ask 2). Read-only; an admin picks the person from Edit plan."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import needs_person
from gtm.modules.marketing_plan import items as items_mod, roles
from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord
from gtm.modules.marketing_plan.schemas import PlanUnassigned


async def queue(session: AsyncSession) -> list[PlanUnassigned]:
    motions = {m.key: m for m in (await session.scalars(select(MotionRecord))).all()}
    by_program = {(m.program_value or m.key): m for m in motions.values()}
    rows: list[PlanUnassigned] = []
    for i in await items_mod.read(session):
        motion = by_program.get(i.program or "")
        for side, role, person in (("owner", i.owner_role, i.owner_id), ("approver", i.approver_role, i.approver_id)):
            if role and person is None and not i.completed and motion is not None:
                rows.append(PlanUnassigned(kind="item", id=i.id, title=i.title, motion_key=motion.key, motion_name=motion.name, channel=i.channel, side=side, role=role, role_label=roles.label(role) or role, due_at=i.due_at))
    for c in (await session.scalars(select(ChannelRecord))).all():
        motion = next((m for m in motions.values() if m.id == c.motion_id), None)
        for side, role, person in (("owner", c.owner_role, c.owner_user_id), ("approver", c.approver_role, c.approver_user_id)):
            if role and person is None and motion is not None:
                rows.append(PlanUnassigned(kind="channel", id=c.id, title=c.name, motion_key=motion.key, motion_name=motion.name, channel=c.name, side=side, role=role, role_label=roles.label(role) or role, due_at=None))
    rows += await needs_person.rows(session)  # approval steps that stop a piece being sent because a role has nobody behind it (X-6)
    return sorted(rows, key=lambda r: (r.due_at is None, r.due_at, r.motion_name, r.title))
