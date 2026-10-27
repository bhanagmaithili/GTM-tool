from __future__ import annotations

from fastapi import APIRouter

from gtm.modules.me.schemas import MeRead
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.flags import enabled_flags

router = APIRouter(prefix="/me", tags=["me"])


@router.get("", response_model=MeRead)
async def get_me(actor: CurrentActor, session: DbSession) -> MeRead:
    return MeRead(
        id=actor.user_id,
        email=actor.email,
        name=actor.name,
        role=actor.role,
        is_admin=actor.is_admin,
        impersonated_by=actor.impersonated_by,
        capabilities=sorted(actor.capabilities),
        flags=await enabled_flags(session, actor),
    )
