"""Give feedback, for everyone, and the board for the people named to use it. Nobody else sees any of it."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, File, Form, Query, Response, UploadFile, status

from gtm.modules.feedback import access as board_access
from gtm.modules.feedback import attachments, board, service
from gtm.modules.feedback.access import Access
from gtm.modules.feedback.schemas import (
    FeedbackAccessBody, FeedbackAccessView, FeedbackActivityItem, FeedbackAttachment, FeedbackAiSwitch, FeedbackCommentIn, FeedbackDuplicateOf, FeedbackEdit, FeedbackItem, FeedbackList, FeedbackMove, FeedbackRef, FeedbackSent, FeedbackSummary,
)  # fmt: skip
from gtm.modules.feedback.vocabulary import FeedbackTab
from gtm.platform.auth import Actor, CurrentActor, CurrentActorMayWriteWhileViewingAs
from gtm.platform.db import DbSession
from gtm.platform.errors import Forbidden, Unprocessable
from gtm.platform.pagination import Paging
from gtm.platform.types import utc_now_naive

router = APIRouter(prefix="/feedback", tags=["feedback"])
MAX_AUDIO_BYTES = 25 * 1024 * 1024


async def _on_the_board(session: DbSession, actor: Actor) -> Access:
    access = await board_access.access_of(session, actor)
    if not access.see:
        raise Forbidden("This page is only for the people feedback goes to.")
    return access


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


@router.get("/access", response_model=FeedbackAccessView)
async def get_feedback_access(session: DbSession, actor: CurrentActor) -> FeedbackAccessView:
    return await board_access.view(session, await _on_the_board(session, actor))


@router.put("/access", response_model=FeedbackAccessView)
async def save_feedback_access(body: FeedbackAccessBody, session: DbSession, actor: CurrentActor) -> FeedbackAccessView:
    access = await _on_the_board(session, actor)
    return await board_access.save(session, actor, access, body, utc_now_naive())


@router.put("/access/ai-read", response_model=FeedbackAccessView)
async def switch_feedback_ai_read(body: FeedbackAiSwitch, session: DbSession, actor: CurrentActor) -> FeedbackAccessView:
    access = await _on_the_board(session, actor)
    return await board_access.set_ai_read(session, actor, access, body.enabled, utc_now_naive())


@router.get("/open", response_model=list[FeedbackRef])
async def get_open_feedback(session: DbSession, actor: CurrentActor, leave_out: uuid.UUID | None = Query(None)) -> list[FeedbackRef]:
    """What a duplicate can be folded into."""
    await _on_the_board(session, actor)
    return await board.open_tasks(session, leave_out)


@router.get("", response_model=FeedbackList)
async def get_feedback(session: DbSession, actor: CurrentActor, paging: Paging, tab: FeedbackTab = Query("review")) -> FeedbackList:
    await _on_the_board(session, actor)
    return await board.listing(session, tab, paging)


@router.patch("/{feedback_id}", response_model=FeedbackItem)
async def edit_feedback(feedback_id: uuid.UUID, body: FeedbackEdit, session: DbSession, actor: CurrentActor) -> FeedbackItem:
    return await board.edit(session, actor, await _on_the_board(session, actor), feedback_id, body, utc_now_naive())


@router.post("/{feedback_id}/move", response_model=FeedbackItem)
async def move_feedback(feedback_id: uuid.UUID, body: FeedbackMove, session: DbSession, actor: CurrentActor) -> FeedbackItem:
    return await board.move(session, actor, await _on_the_board(session, actor), feedback_id, body, utc_now_naive())


@router.post("/{feedback_id}/duplicate", response_model=FeedbackItem)
async def mark_feedback_duplicate(feedback_id: uuid.UUID, body: FeedbackDuplicateOf, session: DbSession, actor: CurrentActor) -> FeedbackItem:
    return await board.mark_duplicate(session, actor, await _on_the_board(session, actor), feedback_id, body.of, utc_now_naive())


@router.post("/{feedback_id}/not-a-duplicate", response_model=FeedbackItem)
async def dismiss_feedback_duplicate(feedback_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> FeedbackItem:
    return await board.dismiss_suggestion(session, actor, await _on_the_board(session, actor), feedback_id, utc_now_naive())


@router.post("/{feedback_id}/read-again", response_model=FeedbackItem)
async def read_feedback_again(feedback_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> FeedbackItem:
    access = await _on_the_board(session, actor)
    return await board.read_again(session, actor, access, feedback_id, (await board_access.load(session)).ai_read_enabled, utc_now_naive())


@router.get("/{feedback_id}/activity", response_model=list[FeedbackActivityItem])
async def get_feedback_activity(feedback_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> list[FeedbackActivityItem]:
    await _on_the_board(session, actor)
    return await board.activity(session, feedback_id)


@router.post("/{feedback_id}/comments", response_model=FeedbackActivityItem, status_code=status.HTTP_201_CREATED)
async def comment_on_feedback(feedback_id: uuid.UUID, body: FeedbackCommentIn, session: DbSession, actor: CurrentActor) -> FeedbackActivityItem:
    return await board.comment(session, actor, await _on_the_board(session, actor), feedback_id, body.body, utc_now_naive())


@router.get("/{feedback_id}/audio", response_class=Response, responses={200: {"content": {"audio/*": {"schema": {"type": "string", "format": "binary"}}}}})
async def get_feedback_audio(feedback_id: uuid.UUID, session: DbSession, actor: CurrentActor) -> Response:
    await _on_the_board(session, actor)
    content_type, data = await service.audio_of(session, feedback_id)
    return Response(content=data, media_type=content_type)


@router.post("/{feedback_id}/attachments", response_model=FeedbackAttachment, status_code=status.HTTP_201_CREATED)
async def attach_to_feedback(
    feedback_id: uuid.UUID, session: DbSession, actor: CurrentActorMayWriteWhileViewingAs, file: UploadFile = File(...), thumbnail: UploadFile | None = File(None),
) -> FeedbackAttachment:
    """One screenshot (png, jpg, webp) or recording (mp4, webm, mov) a request, up to 5 an item. The person who sent it can add for a
    half hour; the board's people any time. An image comes with a small preview the browser made."""
    now = utc_now_naive()
    await attachments.may_add(session, feedback_id, actor.impersonated_by or actor.user_id, (await board_access.access_of(session, actor)).see, now)
    data = await file.read(attachments.MAX_VIDEO_BYTES + 1)
    small = await thumbnail.read(attachments.MAX_THUMBNAIL_BYTES + 1) if thumbnail else None
    return await attachments.add(session, feedback_id, actor.impersonated_by or actor.user_id, file.filename, data, small, now)


def _served(content_type: str, filename: str, data: bytes) -> Response:
    """Only ever as the type its first bytes showed, never as a page, and only to someone signed in."""
    return Response(content=data, media_type=content_type, headers={
        "X-Content-Type-Options": "nosniff", "Content-Disposition": f'inline; filename="{filename}"', "Cache-Control": "private, max-age=300",
        "Content-Security-Policy": "default-src 'none'; sandbox",
    })  # fmt: skip


@router.get("/{feedback_id}/attachments/{attachment_id}", response_class=Response, responses={200: {"content": {"image/*": {}, "video/*": {}}}})
async def get_feedback_attachment(feedback_id: uuid.UUID, attachment_id: uuid.UUID, session: DbSession, actor: CurrentActor, preview: bool = Query(False, description="An image's small preview.")) -> Response:
    await _on_the_board(session, actor)
    return _served(*(await attachments.get(session, feedback_id, attachment_id, preview=preview)))


@router.delete("/{feedback_id}/attachments/{attachment_id}", status_code=status.HTTP_204_NO_CONTENT, response_class=Response)
async def remove_feedback_attachment(feedback_id: uuid.UUID, attachment_id: uuid.UUID, session: DbSession, actor: CurrentActorMayWriteWhileViewingAs) -> Response:
    """The person who sent it, in the half hour they can still add, or a reviewer."""
    access = await board_access.access_of(session, actor)
    await attachments.may_add(session, feedback_id, actor.impersonated_by or actor.user_id, access.review, utc_now_naive())
    await attachments.remove(session, feedback_id, attachment_id, utc_now_naive())
    return Response(status_code=status.HTTP_204_NO_CONTENT)
