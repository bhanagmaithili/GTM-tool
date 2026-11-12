from __future__ import annotations

import uuid

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from gtm.modules.team import presence
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden
from gtm.platform import workspace
from gtm.platform.identity import ADMIN_ROLES, UserRecord, capabilities_for
from gtm.platform.types import UtcDatetime

router = APIRouter(prefix="/team", tags=["team"])


class TeamMember(BaseModel):
    id: uuid.UUID
    name: str
    email: str
    role: str
    partner: bool = Field(default=False, description="Works in Partnerships (the partner_workspace capability). Admins hold every capability, so they are not marked. Pickers list these people first in the partner backlog.")


@router.get("/members", response_model=list[TeamMember])
async def list_team_members(session: DbSession, _actor: CurrentActor) -> list[TeamMember]:
    users = await session.scalars(
        select(UserRecord).where(UserRecord.is_active.is_(True)).order_by(func.lower(UserRecord.name))
    )
    return [TeamMember(id=u.id, name=u.name, email=u.email, role=u.role, partner=u.role not in ADMIN_ROLES and workspace.CAPABILITY in await capabilities_for(session, u.role, u.id)) for u in users]


class MemberPresence(BaseModel):
    user_id: uuid.UUID
    state: presence.State = Field(description="active: using the app now · idle: the app is open but nothing done for 5+ minutes · inactive: not in the app · never: hasn't opened it since presence was tracked.")
    last_seen_at: UtcDatetime | None = Field(description="The last time the app was open for them.")
    last_active_at: UtcDatetime | None = Field(description="The last time they did something in it.")


@router.get("/presence", response_model=list[MemberPresence])
async def get_team_presence(session: DbSession, actor: CurrentActor) -> list[MemberPresence]:
    """Admins and people who manage the team: who is using the CRM now, who is idle, and when everyone else was last in."""
    if not (actor.is_admin or actor.can("manage_users")):
        raise Forbidden("Only admins and people who manage the team can see who's online.")
    seen = await presence.everyone(session)
    users = (await session.scalars(select(UserRecord.id).where(UserRecord.is_active.is_(True)))).all()
    out = []
    for user_id in users:
        state, seen_at, active_at = seen.get(user_id, ("never", None, None))
        out.append(MemberPresence(user_id=user_id, state=state, last_seen_at=seen_at, last_active_at=active_at))
    return out
