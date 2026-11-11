"""Marking a held client meeting as an ROI review, for the AE's ROI-review target: the meeting's type, set by its AE."""
from __future__ import annotations

import uuid

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.plan import qualify
from gtm.modules.plan.ae import ROI_REVIEW
from gtm.modules.plan.first_meetings import MEETINGS
from gtm.modules.plan.schemas import RoiReviewIn
from gtm.platform.audit import bind_actor
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, Unprocessable


async def mark(session: AsyncSession, actor: Actor, meeting_id: uuid.UUID, roi_review: bool) -> RoiReviewIn:
    row = await qualify._meeting(session, meeting_id)
    if not qualify.can_decide(actor, row):
        raise Forbidden("The meeting's AE marks it; admins and the Head of Sales can too.")
    if row.status != "completed":
        raise Unprocessable("Only a meeting that was held can be an ROI review.")
    await bind_actor(session, actor.user_id)
    # Taking the mark back returns it to "other": the type before it was only the calendar's guess.
    await session.execute(update(MEETINGS).where(MEETINGS.c.id == meeting_id).values(meeting_type=ROI_REVIEW if roi_review else "other"))
    await session.commit()
    return RoiReviewIn(roi_review=roi_review)
