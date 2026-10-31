"""The sourcing routes under /api/v1: the two the spec names, and voice uploads, as all uploads go through here. The work lives in the rebuilt app (gtm.modules.sourcing)."""
from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, Body, File, Form, Header, HTTPException, UploadFile, status

from app.core.dependencies import CurrentUser, DBSession
from app.services.upload_limits import read_upload_limited
from gtm.modules.sourcing import events, known, review
from gtm.modules.sourcing.models import CommentAudioRecord
from gtm.modules.sourcing.vocabulary import REVIEW_CAPABILITY
from gtm.platform.identity import capabilities_for
from gtm.platform.types import utc_now_naive

router = APIRouter(tags=["sourcing"])

MAX_VOICE_BYTES = 25 * 1024 * 1024
MAX_VOICE_ACCOUNTS = 200


@router.get("/sourcing/known-domains")
async def known_domains(section: Literal["sales", "partner"], session: DBSession, user: CurrentUser) -> list[dict[str, Any]]:
    """What research is told to skip (spec 5.2)."""
    if REVIEW_CAPABILITY[section] not in await capabilities_for(session, user.role, user.id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This sourcing section isn't part of your role.")
    return known.entries_for_api(await known.build(session, utc_now_naive().date()))


@router.post("/sourcing/voice-comments", status_code=status.HTTP_201_CREATED)
async def voice_comments(
    session: DBSession,
    user: CurrentUser,
    audio: UploadFile = File(...),
    account_ids: list[UUID] = Form(...),
    purpose: Literal["comment", "note"] = Form("comment"),
) -> dict[str, Any]:
    """A spoken comment on one account or a bulk selection. The recording is kept, and transcribed by a worker.

    "comment" asks Studio to look again, once the words are in. "note" sits beside a decision, for people only.
    """
    if len(account_ids) > MAX_VOICE_ACCOUNTS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Pick at most {MAX_VOICE_ACCOUNTS} accounts.")
    capabilities = await capabilities_for(session, user.role, user.id)
    allowed = {section for section, capability in REVIEW_CAPABILITY.items() if capability in capabilities}
    data = await read_upload_limited(audio, MAX_VOICE_BYTES, what="Audio")
    if not data:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "The recording is empty.")
    audio_id, outcome = await review.add_voice(session, user.id, allowed, account_ids, data, audio.content_type or "audio/webm", purpose, utc_now_naive())
    if audio_id:
        from app.tasks.sourcing import transcribe_sourcing_voice

        transcribe_sourcing_voice.delay(str(audio_id))
    return {"changed": outcome.changed, "skipped": outcome.skipped}


@router.post("/deal-stage-notes/audio", status_code=status.HTTP_201_CREATED)
async def stage_note_audio(session: DBSession, user: CurrentUser, audio: UploadFile = File(...)) -> dict[str, UUID]:
    """A spoken stage note, kept until the move that carries it. It's written out once the move is saved."""
    data = await read_upload_limited(audio, MAX_VOICE_BYTES, what="Audio")
    if not data:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "The recording is empty.")
    record = CommentAudioRecord(content_type=audio.content_type or "audio/webm", size_bytes=len(data), data=data, uploaded_by_id=user.id, created_at=utc_now_naive())
    session.add(record)
    await session.commit()
    return {"audio_id": record.id}


@router.post("/studio/events")
async def studio_events(session: DBSession, body: dict[str, Any] = Body(...), x_studio_secret: str | None = Header(default=None)) -> dict[str, Any]:
    """Results from Agent Studio (spec 8.6). No user signs in here: Studio proves itself with a shared secret."""
    if not events.authorized(x_studio_secret):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Studio's secret is missing or wrong.")
    return await events.handle(session, body)
