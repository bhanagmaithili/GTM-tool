"""A6-3: the monthly review-site numbers card. Marketing roles and admins (the same check as the asset routes); anyone else gets 403. Nothing here sends."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from gtm.modules.marketing_assets.service import require_marketing
from gtm.modules.marketing_plan import review_numbers as svc
from gtm.modules.marketing_plan.review_numbers import ReviewNumbers, ReviewNumbersBody, ReviewSaveResult
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.types import utc_now_naive

router = APIRouter(tags=["marketing control panel"])


@router.get("/review-numbers", response_model=ReviewNumbers)
async def review_numbers(session: DbSession, actor: CurrentActor, month: Annotated[str | None, Query(description="YYYY-MM; the current month when not given.")] = None) -> ReviewNumbers:
    """Each review site's count, rating and new reviews for the month, with where each came from."""
    require_marketing(actor)
    return await svc.read(session, month or utc_now_naive().strftime("%Y-%m"))


@router.put("/review-numbers", response_model=ReviewSaveResult)
async def save_review_numbers(body: ReviewNumbersBody, session: DbSession, actor: CurrentActor) -> ReviewSaveResult:
    """Type in the month's numbers (source 'manual'). A month a synced value already fills is left alone and listed; editing a manual number is journaled with who."""
    require_marketing(actor)
    saved, skipped = await svc.save(session, actor.user_id, body)
    await session.commit()
    return ReviewSaveResult(saved=saved, skipped_synced=skipped, numbers=await svc.read(session, body.month))
