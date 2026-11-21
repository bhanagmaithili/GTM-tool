"""GET /content-myday/items: Marketing people only. Nothing here creates, closes or changes anything, posts, sends or starts a paid run; the old My day and tasks are not read or touched."""
from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from gtm.modules.content.service import require_marketing
from gtm.modules.content_plan import access as plan_access
from gtm.modules.content_myday import service
from gtm.modules.content_myday.schemas import StepLines
from gtm.modules.events.checklist import TEAM_ZONE
from gtm.modules.me import work_zone
from gtm.platform import workspace
from gtm.platform.auth import CurrentActor
from gtm.platform.clock import local_day
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden

router = APIRouter(prefix="/content-myday", tags=["content my day"])


@router.get("/items", response_model=StepLines)
async def content_myday_items(
    session: DbSession,
    actor: CurrentActor,
    tz: Annotated[str | None, Query(max_length=64, description="Your time zone; left out: your work zone, else IST, never UTC.")] = None,
) -> StepLines:
    """One line per piece or slot in its current step on the viewer now, for channels with the new flow on. Flag off everywhere: no lines."""
    require_marketing(actor)
    if workspace.current(session) != workspace.MARKETING:
        raise Forbidden("This page is in the Marketing workspace.")
    zone = tz or await work_zone.of_rep(session, actor.user_id) or TEAM_ZONE
    return await service.lines(session, actor.user_id, local_day(zone).date, await plan_access.my_access(session, actor))
