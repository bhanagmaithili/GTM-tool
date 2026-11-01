"""Settings → Integrations → Agent Studio."""
from __future__ import annotations

from fastapi import APIRouter

from gtm.integrations.studio import studio_client
from gtm.modules.sourcing import connection
from gtm.modules.sourcing.schemas import AgentAccessChange, ConnectionView, NewServiceToken
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/studio-connection", tags=["sourcing"])


@router.get("", response_model=ConnectionView)
async def get_studio_connection(session: DbSession, actor: CurrentActor) -> ConnectionView:
    if not actor.is_admin:
        raise Forbidden("Only an admin can see the Agent Studio connection.")
    return await connection.view(session)


@router.post("/test", response_model=ConnectionView)
async def test_studio_connection(session: DbSession, actor: CurrentActor) -> ConnectionView:
    """A small agent call there and back. The answer arrives on its own, so ask for the connection again to see it."""
    return await connection.start_test(session, actor, studio_client(), utc_now_naive())


@router.post("/token", response_model=NewServiceToken)
async def generate_studio_token(session: DbSession, actor: CurrentActor) -> NewServiceToken:
    """Shown this once. A new one ends the last one."""
    return await connection.generate_token(session, actor, utc_now_naive())


@router.delete("/token", response_model=ConnectionView)
async def revoke_studio_token(session: DbSession, actor: CurrentActor) -> ConnectionView:
    return await connection.revoke_token(session, actor, utc_now_naive())


@router.put("/agent", response_model=ConnectionView)
async def save_studio_agent_access(body: AgentAccessChange, session: DbSession, actor: CurrentActor) -> ConnectionView:
    return await connection.save_agent_access(session, actor, body, utc_now_naive())
