"""Feature use: the app says which feature someone opened (once a day each); admins read who uses what."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query, Response

from gtm.modules.adoption import service
from gtm.modules.adoption.schemas import AdoptionReport, FeatureOpened
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden

router = APIRouter(prefix="/adoption", tags=["adoption"])


@router.post("/opened", status_code=204)
async def record_feature_opened(body: FeatureOpened, session: DbSession, actor: CurrentActor) -> Response:
    """Counted once a day per person and feature. Viewing as someone is read-only, so it's never counted as them."""
    await service.opened(session, actor.user_id, body.feature)
    return Response(status_code=204)


@router.get("", response_model=AdoptionReport)
async def get_feature_use(session: DbSession, actor: CurrentActor, days: Annotated[int, Query(ge=7, le=180)] = 28) -> AdoptionReport:
    """Admins: who used each feature in the period, by role, and on how many days. Counts only, never what anyone did."""
    if not actor.is_admin:
        raise Forbidden("Only admins can see feature use.")
    return await service.report(session, days)
