from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter

from gtm.modules.admin import fields, pipeline
from gtm.modules.admin.schemas import FieldRead, FieldUpdate, PipelineRead, PipelineWrite
from gtm.modules.engagement import settings as engagement_settings
from gtm.modules.engagement.schemas import EngagementThresholds
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden

router = APIRouter(prefix="/settings", tags=["settings"])


def _admin(actor: Actor, what: str = "the workspace's fields") -> None:
    if not actor.is_admin:
        raise Forbidden(f"Only admins can change {what}.")


@router.get("/fields", response_model=list[FieldRead])
async def list_setting_fields(session: DbSession, _actor: CurrentActor) -> list[FieldRead]:
    """Every field with workspace options: what it is, its options and defaults, and what an admin may change."""
    return await fields.read_all(session)


@router.put("/fields/{entity}/{field}", response_model=FieldRead)
async def save_setting_field(entity: str, field: str, body: FieldUpdate, session: DbSession, actor: CurrentActor) -> FieldRead:
    """Replace a field's options (admins, or anyone for a field open to everyone). Values never change; new options get one
    from their label. Renamed choices carry through to records."""
    capability = fields.edit_capability(entity, field)
    if not fields.anyone_edits(entity, field) and not (capability and actor.can(capability)):
        _admin(actor)
    return await fields.save(session, entity, field, body.options, actor.user_id, body.renames, body.version)


@router.delete("/fields/{entity}/{field}", response_model=FieldRead)
async def reset_setting_field(entity: str, field: str, session: DbSession, actor: CurrentActor) -> FieldRead:
    """Put a field back on the built-in options (admins)."""
    _admin(actor)
    return await fields.reset(session, entity, field)


@router.get("/pipeline", response_model=PipelineRead)
async def get_pipeline_settings(session: DbSession, _actor: CurrentActor) -> PipelineRead:
    """The deal stages with their funnel step, stall limit, win probability, rules and how many deals each holds."""
    return await pipeline.read(session)


@router.put("/pipeline", response_model=PipelineRead)
async def save_pipeline_settings(body: PipelineWrite, session: DbSession, actor: CurrentActor) -> PipelineRead:
    """Save every stage and what's keyed by it in one go (admins). Removing a stage that holds deals is refused."""
    _admin(actor, "the pipeline")
    return await pipeline.save(session, body, actor.user_id)


@router.get("/engagement", response_model=EngagementThresholds)
async def get_engagement_settings(session: DbSession, _actor: CurrentActor) -> EngagementThresholds:
    """When a deal, account or prospect reads as Engaged, Cooling, Chasing or Waiting on us."""
    return EngagementThresholds(**asdict(await engagement_settings.thresholds(session)))


@router.put("/engagement", response_model=EngagementThresholds)
async def save_engagement_settings(body: EngagementThresholds, session: DbSession, actor: CurrentActor) -> EngagementThresholds:
    """Change the engagement thresholds (admins); every board and record reads them on its next load."""
    _admin(actor, "the engagement thresholds")
    return EngagementThresholds(**asdict(await engagement_settings.save(session, body.model_dump())))
