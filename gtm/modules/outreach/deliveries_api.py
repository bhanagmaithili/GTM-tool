"""The "What went out today" card, and what a rep does with a step that needs them (spec 40.11)."""
from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from gtm.integrations.gmail import Gmail
from gtm.modules.outreach import deliveries, step_actions
from gtm.modules.outreach.delivery_schemas import ContactDeliveries, Deliveries, StepDoneByHand, StepRetry
from gtm.modules.outreach.inboxes_api import gmail_dependency
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/outreach", tags=["outreach"])
_NO_CONTENT = {"status_code": status.HTTP_204_NO_CONTENT}
Mail = Annotated[Gmail, Depends(gmail_dependency)]


@router.get("/deliveries", response_model=Deliveries)
async def get_deliveries(session: DbSession, actor: CurrentActor, rep: uuid.UUID | None = None, on: date | None = Query(default=None, alias="date"), state: str | None = None, tz: str | None = None) -> Deliveries:
    """A rep sees their own. Admins and the sales head choose whose."""
    return await deliveries.build(session, actor, rep, tz, on, state, utc_now_naive())


@router.get("/contacts/{contact_id}/deliveries", response_model=ContactDeliveries)
async def get_contact_deliveries(contact_id: uuid.UUID, session: DbSession, _actor: CurrentActor) -> ContactDeliveries:
    return await deliveries.for_contact(session, contact_id)


@router.post("/steps/{step_id}/retry", **_NO_CONTENT)
async def retry_outreach_step(step_id: uuid.UUID, body: StepRetry, session: DbSession, actor: CurrentActor, gmail: Mail) -> None:
    await step_actions.retry(session, actor, step_id, body.text, gmail, utc_now_naive())


@router.post("/steps/{step_id}/skip", **_NO_CONTENT)
async def skip_outreach_step(step_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    await step_actions.skip(session, actor, step_id, utc_now_naive())


@router.post("/steps/{step_id}/done-by-hand", **_NO_CONTENT)
async def outreach_step_done_by_hand(step_id: uuid.UUID, body: StepDoneByHand, session: DbSession, actor: CurrentActor) -> None:
    await step_actions.done_by_hand(session, actor, step_id, body.note, utc_now_naive())


@router.post("/task-steps/{task_id}/retry", **_NO_CONTENT)
async def retry_outreach_task(task_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    await step_actions.task_retry(session, actor, task_id, utc_now_naive())


@router.post("/task-steps/{task_id}/skip", **_NO_CONTENT)
async def skip_outreach_task(task_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> None:
    await step_actions.task_skip(session, actor, task_id, utc_now_naive())


@router.post("/task-steps/{task_id}/done-by-hand", **_NO_CONTENT)
async def outreach_task_done_by_hand(task_id: uuid.UUID, body: StepDoneByHand, session: DbSession, actor: CurrentActor) -> None:
    await step_actions.task_done_by_hand(session, actor, task_id, body.note, utc_now_naive())
