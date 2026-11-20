"""'Waiting for approval' on the Control panel: the My day definition, in one place.

My day (``myday.marketing_team``: ``_waiting_on`` and ``stale_approvals``) counts an approval as waiting when it is a Marketing task parked at ``needs_approval`` or a Review & send piece at
``in_review``. The Control panel used to count completed tasks with an approver and no approval date, which read 0 while My day showed approvals waiting. This module is the Control panel's
side of the same rule: the piece half (the task half is ``items.Item.awaiting_approval``, which is now ``status == needs_approval``). Read only.
"""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import queues
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.marketing_plan import shared
from gtm.modules.marketing_plan.models import MotionRecord
from gtm.modules.marketing_plan.schemas import PlanItemRow
from gtm.modules.marketing_plan.vocabulary import ITEM_STATUS_LABELS

PIECE_STATUS = "in_review"  # the piece status My day's team load counts as an approval waiting


async def pieces(session: AsyncSession) -> list[Piece]:
    """Review & send pieces waiting for approval, oldest wait first."""
    return list((await session.scalars(select(Piece).where(Piece.status == PIECE_STATUS).order_by(Piece.updated_at))).all())


async def of_motion(session: AsyncSession, motion: MotionRecord) -> list[Piece]:
    """The waiting pieces filed under one motion (the Friday summary)."""
    key_of = await shared.keyer(session)
    mine = key_of(motion.program_value or motion.key, None)[0]
    return [p for p in await pieces(session) if key_of(p.program, None)[0] == mine]


async def piece_rows(session: AsyncSession, motions: list[MotionRecord], people: dict) -> list[PlanItemRow]:
    """One Control panel row per piece waiting for approval, filed under its motion the way the chain and Standard do ('A Be found' is the motion with program value 'be-found')."""
    key_of = await shared.keyer(session)
    by_program = {key_of(m.program_value or m.key, None)[0]: m for m in motions}
    rows = []
    for p in await pieces(session):
        if queues.is_test_title(p.title):  # a test piece is never listed (the same rule My day uses; nothing is deleted)
            continue
        motion = by_program.get(key_of(p.program, None)[0])
        who: uuid.UUID | None = p.author_id or p.owner_id  # the same person My day's stale list names as the owner
        rows.append(PlanItemRow(id=p.id, title=p.title, motion_key=motion.key if motion else None, motion_name=motion.name if motion else None, channel=p.channel,
                                owner=people.get(who) if who else None, approver=people.get(p.approver_id) if p.approver_id else None, due_at=None, status="needs_approval",
                                status_label=ITEM_STATUS_LABELS["needs_approval"], overdue=False, done_when=None, item_type="piece", source="review"))
    return rows
