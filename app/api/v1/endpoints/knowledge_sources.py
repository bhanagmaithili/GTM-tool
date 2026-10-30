"""Fetch a team knowledge source from Google now (Settings → Team knowledge: Add and Refresh call this).

The source itself lives in /api/v2/knowledge; only the Google fetch is here, because it needs the
person's connected Google token, which only this app can read.
"""
from uuid import UUID

from fastapi import APIRouter

from app.core.dependencies import DBSession, DirectUser
from app.core.exceptions import ForbiddenError, NotFoundError
from app.services.knowledge_sources import fetch_source
from gtm.modules.knowledge import service as knowledge
from gtm.platform.identity import ADMIN_ROLES, capabilities_for

router = APIRouter(prefix="/knowledge-sources", tags=["knowledge-sources"])


async def _require_editor(session: DBSession, current_user) -> None:
    if current_user.role not in ADMIN_ROLES and "manage_knowledge" not in await capabilities_for(session, current_user.role, current_user.id):
        raise ForbiddenError("Admins and whoever manages the team change team knowledge.")


@router.post("/data-room/read", status_code=202)
async def read_data_room_now(session: DBSession, current_user: DirectUser) -> dict:
    """Read the Data room into team knowledge now, with the signed-in person's Google account first. It runs in the background."""
    await _require_editor(session, current_user)
    from app.tasks.knowledge_sources import read_data_room

    read_data_room.delay(str(current_user.id))
    return {"status": "started"}


@router.post("/{source_id}/fetch")
async def fetch_knowledge_source(source_id: UUID, session: DBSession, current_user: DirectUser) -> dict:
    """Fetch the file with the signed-in person's connected Google account; returns fetched, unchanged or error."""
    await _require_editor(session, current_user)
    sources = await knowledge.google_sources(session, source_id)
    if not sources:
        raise NotFoundError("That Google source doesn't exist, or it was removed.")
    return {"status": await fetch_source(session, sources[0], user_id=current_user.id, force=True)}
