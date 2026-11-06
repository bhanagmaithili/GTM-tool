"""The routes machines use, with a key rather than a person's sign-in, and the routes an approver uses to make those keys."""
from __future__ import annotations

import os
import uuid

from fastapi import APIRouter, Response, status

from gtm.modules.feedback import access as board_access
from gtm.modules.feedback import agent, board, keys
from gtm.modules.feedback.keys import BuildKey, LiveKey
from gtm.modules.feedback.schemas import AgentLive, AgentLiveResult, AgentProgress, AgentTask, AgentTasks, FeedbackKeyCreated, FeedbackKeyNew, FeedbackKeyView
from gtm.modules.feedback.vocabulary import LIVE_LABEL
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.errors import Unprocessable
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/feedback", tags=["feedback"])


@router.get("/keys", response_model=list[FeedbackKeyView])
async def get_feedback_keys(session: DbSession, actor: CurrentActor) -> list[FeedbackKeyView]:
    return await keys.views(session, await board_access.access_of(session, actor))


@router.post("/keys", response_model=FeedbackKeyCreated, status_code=status.HTTP_201_CREATED)
async def create_feedback_key(body: FeedbackKeyNew, session: DbSession, actor: CurrentActor) -> FeedbackKeyCreated:
    return await keys.create(session, actor, await board_access.access_of(session, actor), body.scope, utc_now_naive())


@router.delete("/keys/{key_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
async def revoke_feedback_key(key_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> Response:
    await keys.revoke(session, actor, await board_access.access_of(session, actor), key_id, utc_now_naive())
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/agent/tasks", response_model=AgentTasks)
async def get_feedback_agent_tasks(session: DbSession, _key: BuildKey) -> AgentTasks:
    """The approved work to build next, for the build key."""
    tasks = await agent.tasks_to_build(session)
    await session.commit()
    return tasks


@router.post("/agent/{feedback_id}/progress", response_model=AgentTask)
async def report_feedback_progress(feedback_id: uuid.UUID, body: AgentProgress, session: DbSession, _key: BuildKey) -> AgentTask:
    return await agent.progress(session, feedback_id, body, utc_now_naive())


@router.get("/agent/{feedback_id}/attachments/{attachment_id}", response_class=Response, responses={200: {"content": {"image/*": {}}}})
async def get_feedback_agent_attachment(feedback_id: uuid.UUID, attachment_id: uuid.UUID, session: DbSession, _key: BuildKey) -> Response:
    """A screenshot on approved work, for the build session to look at. Images only: a recording is for people to watch."""
    return await agent.screenshot(session, feedback_id, attachment_id)


@router.get("/agent/built", response_model=AgentTasks)
async def get_feedback_built(session: DbSession, _key: LiveKey) -> AgentTasks:
    """What's built and waiting for a deploy, for the live key."""
    tasks = await agent.tasks_built(session)
    await session.commit()
    return tasks


@router.post("/agent/live", response_model=AgentLiveResult)
async def mark_feedback_live(body: AgentLive, session: DbSession, _key: LiveKey) -> AgentLiveResult:
    """After a deploy's been checked, for the live key. Refused unless the build named is the one this server is running. It tells everyone who raised it, once."""
    if not body.ids:
        raise Unprocessable("Name the tasks that deploy carried.")
    told = await board.mark_live(session, LIVE_LABEL, body.ids, body.deployed_sha, os.getenv("BEACON_GIT_SHA"), utc_now_naive())
    return AgentLiveResult(live=len(body.ids), told=told)
