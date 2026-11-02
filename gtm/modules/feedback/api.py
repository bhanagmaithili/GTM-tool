"""Give feedback, for everyone, and the page where the people it goes to act on it."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, File, Form, Query, Response, UploadFile, status

from gtm.modules.feedback import service
from gtm.modules.feedback.schemas import FeedbackChange, FeedbackItem, FeedbackList, FeedbackSent, FeedbackStatus, FeedbackSummary
from gtm.platform.auth import CurrentActor, CurrentActorMayWriteWhileViewingAs
from gtm.platform.db import DbSession
from gtm.platform.errors import Unprocessable
from gtm.platform.pagination import Paging
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/feedback", tags=["feedback"])
MAX_AUDIO_BYTES = 25 * 1024 * 1024


@router.post("", response_model=FeedbackSent, status_code=status.HTTP_201_CREATED)
async def send_feedback(session: DbSession, actor: CurrentActorMayWriteWhileViewingAs, page: str = Form(...), text: str | None = Form(None), audio: UploadFile | None = File(None)) -> FeedbackSent:
    """Typed, a voice note, or both. The one write open to someone viewing as a rep, as what they see there is worth saying."""
    data = await audio.read(MAX_AUDIO_BYTES + 1) if audio else None
    if data and len(data) > MAX_AUDIO_BYTES:
        raise Unprocessable("That recording's over 25 MB. Record a shorter one, or type it.")
    row = await service.send(session, actor, text, page, data, audio.content_type if audio else None, utc_now_naive())
    return FeedbackSent(id=row.id)


@router.get("/summary", response_model=FeedbackSummary)
async def get_feedback_summary(session: DbSession, actor: CurrentActor) -> FeedbackSummary:
    return await service.summary(session, actor)


@router.get("", response_model=FeedbackList)
async def get_feedback(session: DbSession, actor: CurrentActor, paging: Paging, feedback_status: FeedbackStatus | None = Query(None, alias="status")) -> FeedbackList:
    await service.require_reviewer(session, actor)
    return await service.listing(session, feedback_status, paging)


@router.patch("/{feedback_id}", response_model=FeedbackItem)
async def change_feedback(feedback_id: uuid.UUID, body: FeedbackChange, session: DbSession, actor: CurrentActor) -> FeedbackItem:
    await service.require_reviewer(session, actor)
    return await service.change(session, actor, feedback_id, body, utc_now_naive())


@router.get("/{feedback_id}/audio", response_class=Response, responses={200: {"content": {"audio/*": {"schema": {"type": "string", "format": "binary"}}}}})
async def get_feedback_audio(feedback_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> Response:
    await service.require_reviewer(session, actor)
    content_type, data = await service.audio_of(session, feedback_id)
    return Response(content=data, media_type=content_type)
