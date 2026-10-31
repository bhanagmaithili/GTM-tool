"""The Training library, What's new and the admin report."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, status

from gtm.modules.training import service
from gtm.modules.training.schemas import ProgressBody, TrainingHome, TrainingReport
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/training", tags=["training"])


@router.get("", response_model=TrainingHome)
async def get_training(session: DbSession, actor: CurrentActor) -> TrainingHome:
    return await service.home(session, actor)


@router.post("/releases/{release_id}/later", status_code=status.HTTP_204_NO_CONTENT)
async def later_for_release(release_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    await service.later(session, actor, release_id, utc_now_naive())


@router.post("/progress", status_code=status.HTTP_204_NO_CONTENT)
async def record_training_progress(body: ProgressBody, session: DbSession, actor: CurrentActor) -> None:
    await service.record(session, actor, body, utc_now_naive())


@router.get("/report", response_model=TrainingReport)
async def get_training_report(session: DbSession, actor: CurrentActor) -> TrainingReport:
    return await service.report(session, actor)
