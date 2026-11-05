from __future__ import annotations

import json
from typing import Annotated

from fastapi import APIRouter, Path, Response
from pydantic import BaseModel

from gtm.modules.me.schemas import MeRead, Preference, PreferenceWrite
from gtm.modules.team import presence
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Unprocessable
from gtm.platform.flags import enabled_flags
from gtm.platform.identity import personal
from gtm.platform import view_as
from gtm.platform.preferences import KEY_PATTERN, MAX_BYTES, get_preference, set_preference
from gtm.platform.workspace import CAPABILITY, home_workspace, workspaces_of

PreferenceKey = Annotated[str, Path(pattern=KEY_PATTERN, description='Namespaced by screen, e.g. "prospects.list".')]

router = APIRouter(prefix="/me", tags=["me"])
# The workspace switcher remembers the last one chosen (spec 46.3).
LAST_WORKSPACE = "workspace.last"


@router.get("", response_model=MeRead)
async def get_me(actor: CurrentActor, session: DbSession) -> MeRead:
    granted = sorted(name for name, allowed in (await personal(session, actor.user_id)).items() if allowed)
    return MeRead(
        id=actor.user_id,
        email=actor.email,
        name=actor.name,
        role=actor.role,
        is_admin=actor.is_admin,
        impersonated_by=actor.impersonated_by,
        view_only=actor.impersonated_by is not None and not await view_as.may_write(session, actor.impersonated_by),
        capabilities=sorted(actor.capabilities),
        personal_capabilities=granted,
        flags=await enabled_flags(session, actor),
        workspaces=workspaces_of(actor),
        home_workspace=home_workspace(actor, await get_preference(session, actor.user_id, LAST_WORKSPACE), given=CAPABILITY in granted),
    )


@router.get("/preferences/{key}", response_model=Preference)
async def get_my_preference(key: PreferenceKey, actor: CurrentActor, session: DbSession) -> Preference:
    return Preference(key=key, value=await get_preference(session, actor.user_id, key))


@router.put("/preferences/{key}", response_model=Preference)
async def set_my_preference(key: PreferenceKey, body: PreferenceWrite, actor: CurrentActor, session: DbSession) -> Preference:
    """Save how you like a screen set up (columns, views); it follows you to any device."""
    if len(json.dumps(body.value)) > MAX_BYTES:
        raise Unprocessable("That preference is too large to save.")
    await set_preference(session, actor.user_id, key, body.value)
    return Preference(key=key, value=body.value)


class Heartbeat(BaseModel):
    active: bool = False


@router.post("/heartbeat", status_code=204)
async def record_heartbeat(body: Heartbeat, actor: CurrentActor, session: DbSession) -> Response:
    """The open app says it's still open, every minute, and whether you did anything lately. Viewing as someone is read-only,
    so it never counts as them."""
    await presence.beat(session, actor.user_id, body.active)
    return Response(status_code=204)
