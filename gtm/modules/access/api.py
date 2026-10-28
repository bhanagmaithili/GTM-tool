"""Settings → Roles & permissions and the access log. Everyone may read the permissions; only admins change them."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Query, Response

from gtm.modules.access import service
from gtm.modules.access.schemas import AccessLog, AccessView, ExportNote, PersonalUpdate, RolesUpdate
from gtm.platform import access_log
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden

router = APIRouter(prefix="/access", tags=["access"])


@router.get("/permissions", response_model=AccessView)
async def get_permissions(session: DbSession, actor: CurrentActor) -> AccessView:
    return await service.view(session, actor)


@router.put("/roles", response_model=AccessView)
async def save_role_permissions(body: RolesUpdate, session: DbSession, actor: CurrentActor) -> AccessView:
    return await service.save_roles(session, actor, body)


@router.put("/people/{user_id}", response_model=AccessView)
async def save_personal_permission(user_id: uuid.UUID, body: PersonalUpdate, session: DbSession, actor: CurrentActor) -> AccessView:
    return await service.save_personal(session, actor, user_id, body)


@router.get("/log", response_model=AccessLog)
async def get_access_log(session: DbSession, actor: CurrentActor, action: str | None = Query(None), limit: int = Query(200, ge=1, le=1000)) -> AccessLog:
    return await service.log(session, actor, action, limit)


@router.post("/exports", status_code=204)
async def note_export(body: ExportNote, session: DbSession, actor: CurrentActor) -> Response:
    """Before a list is saved as CSV in the browser: needs "Export lists", and the export is logged."""
    if not actor.can("export_data"):
        raise Forbidden("Exports aren't part of your role.")
    await access_log.record(session, actor_id=actor.user_id, action="export", summary=f"Exported {body.rows} rows: {body.what}", detail=body.model_dump())
    await session.commit()
    return Response(status_code=204)
