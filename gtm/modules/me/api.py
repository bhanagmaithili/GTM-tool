from __future__ import annotations

import json
from typing import Annotated

from fastapi import APIRouter, Path

from gtm.modules.me.schemas import MeRead, Preference, PreferenceWrite
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Unprocessable
from gtm.platform.flags import enabled_flags
from gtm.platform.preferences import KEY_PATTERN, MAX_BYTES, get_preference, set_preference
from gtm.platform.scope import in_team

PreferenceKey = Annotated[str, Path(pattern=KEY_PATTERN, description='Namespaced by screen, e.g. "prospects.list".')]

router = APIRouter(prefix="/me", tags=["me"])


@router.get("", response_model=MeRead)
async def get_me(actor: CurrentActor, session: DbSession) -> MeRead:
    flags = await enabled_flags(session, actor)
    return MeRead(
        id=actor.user_id,
        email=actor.email,
        name=actor.name,
        role=actor.role,
        is_admin=actor.is_admin,
        impersonated_by=actor.impersonated_by,
        capabilities=sorted(actor.capabilities),
        # The classic app can't keep the agency to its book, so it always gets the rebuilt one.
        flags=sorted({*flags, "shell_v2"}) if not in_team(actor) else flags,
        in_team=in_team(actor),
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
