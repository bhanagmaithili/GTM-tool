"""An account page's Review later: set it aside until a date, see that it is, or bring it back."""
from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import service as accounts
from gtm.modules.migration import set_aside
from gtm.modules.sourcing.models import ReviewCommentRecord, SourcingAccountRecord
from gtm.platform.audit import bind_actor
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Conflict
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/accounts", tags=["accounts"])


class ReviewLaterIn(BaseModel):
    on: date
    note: str | None = Field(default=None, max_length=2000)


class ReviewLaterView(BaseModel):
    on: date
    by: PersonRef | None
    note: str | None = Field(description="The latest comment left when it was set aside.")


async def _view(session: AsyncSession, row: SourcingAccountRecord) -> ReviewLaterView:
    person = await session.get(UserRecord, row.reviewed_by_id) if row.reviewed_by_id else None
    note = await session.scalar(select(ReviewCommentRecord.text).where(ReviewCommentRecord.sourcing_account_id == row.id).order_by(ReviewCommentRecord.created_at.desc()).limit(1))
    return ReviewLaterView(on=row.review_after, by=PersonRef(id=person.id, name=person.name) if person else None, note=note)  # type: ignore[arg-type]


@router.get("/{account_id}/review-later", response_model=ReviewLaterView | None)
async def get_account_review_later(account_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> ReviewLaterView | None:
    row = await set_aside.waiting_row(session, account_id, utc_now_naive().date())
    return await _view(session, row) if row else None


@router.put("/{account_id}/review-later", response_model=ReviewLaterView)
async def set_account_review_later(account_id: uuid.UUID, body: ReviewLaterIn, session: DbSession, actor: CurrentActor) -> ReviewLaterView:
    """Out of prospecting and sourcing until that day, when Annie gets a task. Anyone already in a campaign carries on."""
    await accounts.ensure_can_edit(session, actor, account_id)
    await bind_actor(session, actor.user_id)
    now = utc_now_naive()
    _done, skipped = await set_aside.review_later(session, actor.user_id, [account_id], body.on, now, body.note)
    if skipped:
        raise Conflict(f"This account can't be set aside: {skipped[0].split(': ', 1)[1]}.")
    row = await set_aside.waiting_row(session, account_id, now.date())
    view = await _view(session, row)  # type: ignore[arg-type]
    await session.commit()
    return view


@router.delete("/{account_id}/review-later", status_code=204)
async def bring_account_back(account_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    await accounts.ensure_can_edit(session, actor, account_id)
    await bind_actor(session, actor.user_id)
    await set_aside.bring_back(session, account_id, utc_now_naive())
    await session.commit()
