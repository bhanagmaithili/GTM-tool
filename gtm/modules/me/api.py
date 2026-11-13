from __future__ import annotations

import json
import uuid
from typing import Annotated
from zoneinfo import available_timezones

from fastapi import APIRouter, Path, Response
from pydantic import BaseModel

from gtm.modules.me import work_zone
from gtm.modules.sequences import engine
from gtm.modules.me.schemas import MeRead, Preference, PreferenceWrite, WorkZone, WorkZoneOption, WorkZoneWrite
from gtm.modules.team import presence
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Unprocessable
from gtm.platform.flags import enabled_flags
from gtm.platform.identity import UserRecord, personal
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


async def _work_zone(session: DbSession, user_id: uuid.UUID) -> WorkZone:
    named = {name for name, _ in work_zone.FRIENDLY}
    others = sorted(name for name in available_timezones() if "/" in name and name not in named and not name.startswith(("Etc/", "posix", "right", "SystemV")))
    return WorkZone(
        work_timezone=await work_zone.of_rep(session, user_id), workspace_timezone=(await engine.settings(session)).get("workspace_timezone") or "UTC",
        friendly=[WorkZoneOption(name=name, label=label) for name, label in work_zone.FRIENDLY], others=others,
    )


@router.get("/work-timezone", response_model=WorkZone)
async def get_work_timezone(actor: CurrentActor, session: DbSession) -> WorkZone:
    """Your work time zone, with the choices the selector offers."""
    return await _work_zone(session, actor.user_id)


@router.put("/work-timezone", response_model=WorkZone)
async def set_work_timezone(body: WorkZoneWrite, actor: CurrentActor, session: DbSession) -> WorkZone:
    """Saved until you change it. Null clears it, back to the workspace's zone. Viewing as someone never changes their setting."""
    name = work_zone.validated(body.work_timezone)
    if actor.impersonated_by is not None:
        raise Unprocessable("You are viewing as someone, so their time zone cannot be changed.")
    user = await session.get(UserRecord, actor.user_id)
    user.work_timezone = name
    await session.commit()
    return await _work_zone(session, actor.user_id)


class Heartbeat(BaseModel):
    active: bool = False


@router.post("/heartbeat", status_code=204)
async def record_heartbeat(body: Heartbeat, actor: CurrentActor, session: DbSession) -> Response:
    """The open app says it's still open, every minute, and whether you did anything lately. Viewing as someone is read-only,
    so it never counts as them."""
    await presence.beat(session, actor.user_id, body.active)
    return Response(status_code=204)
