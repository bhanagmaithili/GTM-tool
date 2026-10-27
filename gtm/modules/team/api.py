from __future__ import annotations

import uuid

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import func, select

from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.identity import UserRecord

router = APIRouter(prefix="/team", tags=["team"])


class TeamMember(BaseModel):
    id: uuid.UUID
    name: str
    email: str
    role: str


@router.get("/members", response_model=list[TeamMember])
async def list_team_members(session: DbSession, _actor: CurrentActor) -> list[TeamMember]:
    users = await session.scalars(
        select(UserRecord).where(UserRecord.is_active.is_(True)).order_by(func.lower(UserRecord.name))
    )
    return [TeamMember(id=u.id, name=u.name, email=u.email, role=u.role) for u in users]
