from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Response
from fastapi.responses import StreamingResponse

from gtm.modules.assistant import chat, service, usage
from gtm.modules.assistant.playbooks import BY_KEY, for_page
from gtm.modules.assistant.schemas import (
    ActionDecision,
    AiSettingsRead,
    AiSettingsWrite,
    SendMessage,
    Starter,
    ThreadCreate,
    ThreadDetail,
    ThreadSummary,
    ThreadUpdate,
    UsageReport,
    ZippyHealth,
    ZippyStatus,
)
from gtm.modules.knowledge import retrieval as team_knowledge
from gtm.modules.prompts import service as prompts
from gtm.platform import ai
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.config import get_settings
from gtm.platform.db import BackgroundSessions, DbSession
from gtm.platform.errors import NotFound, BadRequest, Forbidden, Problem

router = APIRouter(prefix="/assistant", tags=["assistant"])
TimeZone = Annotated[str, Query(max_length=64, description="Your time zone, for 'today'.")]


class NotSetUp(Problem):
    status = 503
    title = "Zippy isn't set up"


class OverLimit(Problem):
    status = 429
    title = "Monthly limit reached"


async def _blocked(session: DbSession, actor: Actor) -> str | None:
    if actor.impersonated_by:
        return "Zippy is off while you view the CRM as someone else."
    if reason := await ai.workspace_blocked(session):
        return reason
    limit, _ = await service.limits(session)
    spent = await ai.spent_this_month(session, actor.user_id, "zippy")
    if limit is not None and spent >= limit:
        return f"You've used ${spent:.2f} of your ${limit:.2f} Zippy allowance this month. An admin can raise it in Settings → AI usage."
    return None


@router.get("/status", response_model=ZippyStatus)
async def get_zippy_status(session: DbSession, actor: CurrentActor, client: ai.Claude, page: str = "home") -> ZippyStatus:
    """Whether Zippy can answer for you, what you've spent this month, and the starters for the page you're on."""
    limit, _ = await service.limits(session)
    reason = await _blocked(session, actor)
    starters = [Starter(key=p.key, label=p.label, ask=p.ask) for p in for_page(page, actor.role)]
    return ZippyStatus(
        configured=client is not None, available=client is not None and reason is None,
        reason=reason if client is not None else "Zippy needs a Claude key on the server: an admin has to add it.",
        model=get_settings().zippy_model, spent_usd=float(await ai.spent_this_month(session, actor.user_id, "zippy")),
        limit_usd=float(limit) if limit is not None else None, starters=starters,
    )  # fmt: skip


@router.get("/threads", response_model=list[ThreadSummary])
async def list_zippy_threads(session: DbSession, actor: CurrentActor) -> list[ThreadSummary]:
    """Your conversations, pinned first, then the most recent. Private: an admin viewing as you sees none."""
    if actor.impersonated_by:
        return []
    return await service.threads(session, actor.user_id)


@router.post("/threads", response_model=ThreadSummary, status_code=201)
async def create_zippy_thread(body: ThreadCreate, session: DbSession, actor: CurrentActor) -> ThreadSummary:
    return await service.create(session, actor.user_id, body.context)


@router.get("/threads/{thread_id}", response_model=ThreadDetail)
async def get_zippy_thread(thread_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> ThreadDetail:
    if actor.impersonated_by:
        raise NotFound("Conversations are private: they aren't shown while viewing as someone.")
    return await service.detail(session, actor.user_id, thread_id)


@router.patch("/threads/{thread_id}", response_model=ThreadSummary)
async def update_zippy_thread(thread_id: uuid.UUID, body: ThreadUpdate, session: DbSession, actor: CurrentActor) -> ThreadSummary:
    return await service.update(session, actor.user_id, thread_id, body.title, body.pinned)


@router.delete("/threads/{thread_id}", status_code=204)
async def delete_zippy_thread(thread_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> Response:
    await service.remove(session, actor.user_id, thread_id)
    return Response(status_code=204)


@router.post("/threads/{thread_id}/messages", response_class=StreamingResponse, responses={200: {"content": {"text/event-stream": {}}}})
async def send_zippy_message(
    thread_id: uuid.UUID, body: SendMessage, session: DbSession, actor: CurrentActor, sessions: BackgroundSessions, client: ai.Claude, tz: TimeZone = "UTC"
) -> StreamingResponse:  # fmt: skip
    """Ask Zippy. The answer streams as server-sent events: start, thinking, step, text, card, then done with the stored message."""
    if client is None:
        raise NotSetUp("Zippy needs a Claude key on the server: an admin has to add it.")
    reason = await _blocked(session, actor)
    if reason:
        raise (Forbidden(reason) if actor.impersonated_by else OverLimit(reason))
    await service.owned(session, actor.user_id, thread_id)
    playbook = BY_KEY.get(body.playbook or "")
    question = (body.text or "").strip() or (playbook.ask if playbook else "")
    if not question:
        raise BadRequest("Ask Zippy something.")
    _, company = await service.limits(session)
    brief = await team_knowledge.standing_brief(session, actor)
    writing = await prompts.writing_guide(session)
    stream = chat.turn(sessions, client, actor, thread_id, question, playbook, body.context, tz, company, brief, writing)
    return StreamingResponse(stream, media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/actions/{action_id}", status_code=204)
async def decide_zippy_action(action_id: uuid.UUID, body: ActionDecision, session: DbSession, actor: CurrentActor) -> Response:
    """Record what happened to a card: applied (the page's write ran), dismissed, or failed with the error."""
    await service.decide(session, actor.user_id, action_id, body.status, body.error, body.result)
    return Response(status_code=204)


def _admin(actor: Actor) -> None:
    if not actor.is_admin:
        raise Forbidden("Only admins can see and change AI usage settings.")


@router.get("/usage", response_model=UsageReport)
async def get_ai_usage(session: DbSession, actor: CurrentActor, days: Annotated[int, Query(ge=1, le=365)] = 30) -> UsageReport:
    """Admins: AI spend by person, feature, model and day, and the latest calls. Amounts only, never what was asked."""
    _admin(actor)
    return await usage.report(session, days)


@router.get("/health", response_model=ZippyHealth)
async def get_zippy_health(session: DbSession, actor: CurrentActor) -> ZippyHealth:
    """Admins: answers and failed turns per day this past week, and what broke. Counts only, never what was asked."""
    _admin(actor)
    return await usage.health(session)


@router.get("/settings", response_model=AiSettingsRead)
async def get_ai_settings(session: DbSession, actor: CurrentActor) -> AiSettingsRead:
    _admin(actor)
    return await service.read_settings(session)


@router.put("/settings", response_model=AiSettingsRead)
async def save_ai_settings(body: AiSettingsWrite, session: DbSession, actor: CurrentActor) -> AiSettingsRead:
    """Admins: the monthly limit per person and the company context Zippy works from."""
    _admin(actor)
    return await service.write_settings(session, body, actor.user_id)
