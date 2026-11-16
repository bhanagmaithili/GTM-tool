"""GET /events/my-deliverables: the signed-in person's event deliverables due. Any signed-in user sees only their own. Not on the Finance allow-list, so Finance is refused."""
from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, Query

from gtm.modules.events import deliverables
from gtm.modules.events.deliverables_schemas import MyDeliverables
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.types import utc_now_naive

router = APIRouter()


@router.get("/my-deliverables", response_model=MyDeliverables)
async def my_event_deliverables(
    session: DbSession, actor: CurrentActor,
    today: date | None = Query(None, description="The caller's own date (the browser's day); the server's UTC date when omitted."),
    workspace: Literal["sales", "marketing"] | None = Query(None, description="Which workspace's list; the caller's own when omitted."),
) -> MyDeliverables:
    """Open event tasks and open checklist items owned by the caller with a due date: overdue, due today, and the next 14 days. Read only."""
    return await deliverables.build(session, actor.user_id, today or utc_now_naive().date(), workspace)
