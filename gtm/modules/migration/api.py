"""Settings → Migration. Admins only."""
from __future__ import annotations

import uuid

from fastapi import APIRouter

from gtm.modules.migration import service
from gtm.modules.migration.schemas import MigrationOverview, MigrationSettingsChange, SnapshotConfirm
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/migration", tags=["migration"])


@router.get("", response_model=MigrationOverview)
async def get_migration(session: DbSession, actor: CurrentActor) -> MigrationOverview:
    return await service.overview(session, actor)


@router.post("/snapshot", response_model=MigrationOverview)
async def confirm_migration_snapshot(body: SnapshotConfirm, session: DbSession, actor: CurrentActor) -> MigrationOverview:
    """Says the snapshot exists, and lets the CRM-only jobs start."""
    return await service.confirm_snapshot(session, actor, body, utc_now_naive())


@router.post("/start-studio", response_model=MigrationOverview)
async def start_migration_studio_runs(session: DbSession, actor: CurrentActor) -> MigrationOverview:
    return await service.start_studio(session, actor, utc_now_naive())


@router.put("/settings", response_model=MigrationOverview)
async def change_migration_settings(body: MigrationSettingsChange, session: DbSession, actor: CurrentActor) -> MigrationOverview:
    return await service.change_settings(session, actor, body, utc_now_naive())


@router.post("/jobs/{key}/stop", response_model=MigrationOverview)
async def stop_migration_job(key: str, session: DbSession, actor: CurrentActor) -> MigrationOverview:
    return await service.stop(session, actor, key, utc_now_naive())


@router.post("/jobs/{key}/resume", response_model=MigrationOverview)
async def resume_migration_job(key: str, session: DbSession, actor: CurrentActor) -> MigrationOverview:
    return await service.resume(session, actor, key, utc_now_naive())


@router.post("/batches/{batch_id}/undo", response_model=MigrationOverview)
async def undo_migration_batch(batch_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> MigrationOverview:
    return await service.undo_batch(session, actor, batch_id, utc_now_naive())
