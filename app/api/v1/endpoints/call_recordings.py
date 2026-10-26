"""
Call recording endpoints — rep records a manual call (phone on
speakerphone, laptop mic captures both sides), uploads the audio for
transcription + AI disposition classification.

Audio is NOT persisted long-term. The POST hands the bytes to the worker
through a short-TTL Redis key, queues a Celery task, and returns the
recording row. The task transcribes, classifies, deletes the key, and
updates the row to `ready`. The frontend polls the GET endpoint until
status is `ready` (or `failed`).

  POST  /api/v1/calls/recordings/                  — multipart audio upload
  GET   /api/v1/calls/recordings/?contact_id=...   — list a contact's recordings
  GET   /api/v1/calls/recordings/{id}              — poll for transcription status
  PATCH /api/v1/calls/recordings/{id}              — edit transcript / disposition / summary
  POST  /api/v1/calls/recordings/{id}/retry        — re-queue transcription after a failure
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Optional
from uuid import UUID

import redis.asyncio as aioredis
from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel
from sqlmodel import select

from app.config import settings
from app.core.dependencies import CurrentUser, DBSession
from app.models.call_recording import CALL_RECORDING_STATUSES, CallRecording, CallRecordingRead
from app.services.contact_access import get_call_loggable_contact, get_visible_contact
from app.services.upload_limits import read_upload_limited

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/calls/recordings", tags=["call-recordings"])


# Reject pathologically large uploads at the boundary so a runaway tab
# can't fill disk. 60 minutes of audio/webm @ ~16kbps mono opus is
# ~7 MB; cap at 50 MB which covers ~6 hours and still bounds the blast
# radius if a browser misbehaves.
_MAX_AUDIO_BYTES = 50 * 1024 * 1024

# One async client (and connection pool) for the API process. Handing up to
# 50 MB to Redis with the sync client, on a fresh connection per request,
# blocked the event loop — every other request on the pod — for the whole
# transfer. Raw bytes (no decode): the worker reads them back as audio.
_audio_redis = aioredis.from_url(settings.REDIS_URL)


async def _get_recording_for_user(
    session,
    user,
    recording_id: UUID,
    *,
    edit: bool = False,
) -> CallRecording:
    recording = (
        await session.execute(select(CallRecording).where(CallRecording.id == recording_id))
    ).scalar_one_or_none()
    if not recording:
        raise HTTPException(404, "Recording not found.")
    if recording.contact_id:
        await get_visible_contact(session, user, recording.contact_id)
    if edit and not user.is_admin and recording.created_by_id != user.id:
        raise HTTPException(404, "Recording not found.")
    return recording


@router.post("/", response_model=CallRecordingRead, status_code=201)
async def upload_call_recording(
    session: DBSession,
    user: CurrentUser,
    audio: UploadFile = File(...),
    contact_id: Optional[UUID] = Form(default=None),
    deal_id: Optional[UUID] = Form(default=None),
    consent_acknowledged_at: Optional[datetime] = Form(default=None),
    duration_seconds: Optional[int] = Form(default=None),
):
    """Receive a recorded audio blob, persist to /tmp, queue transcription.

    The audio file lives on the worker filesystem only for the duration
    of the Celery task (~10-30s). The task is responsible for deleting it
    in both the success and failure paths.
    """
    # A recording must attach to a contact OR a deal. The deal detail recorder
    # passes deal_id (contact optional); the prospect drawer passes contact_id.
    if contact_id is None and deal_id is None:
        raise HTTPException(400, "A recording must be linked to a contact or a deal.")
    if contact_id is not None:
        await get_call_loggable_contact(session, user, contact_id)

    audio_bytes = await read_upload_limited(audio, _MAX_AUDIO_BYTES, what="Audio")
    if not audio_bytes:
        raise HTTPException(400, "Empty audio payload.")

    # The column is TIMESTAMP WITHOUT TIME ZONE — asyncpg refuses to
    # insert a tz-aware datetime into it, and the frontend sends an ISO
    # string with a "Z" suffix (becomes tz-aware after FastAPI parses
    # it). Convert to UTC then strip the tzinfo so the DB sees a naive
    # UTC datetime — same convention used elsewhere in the codebase.
    from datetime import timezone
    # Without an acknowledgement from the client, store none rather than
    # stamping "now": the column is the record of when the rep saw the notice.
    consent_ts = consent_acknowledged_at
    if consent_ts is not None and consent_ts.tzinfo is not None:
        consent_ts = consent_ts.astimezone(timezone.utc).replace(tzinfo=None)

    recording = CallRecording(
        contact_id=contact_id,
        deal_id=deal_id,
        created_by_id=user.id,
        status="uploaded",
        consent_acknowledged_at=consent_ts,
        audio_size_bytes=len(audio_bytes),
        audio_duration_seconds=duration_seconds,
    )
    session.add(recording)
    await session.commit()
    await session.refresh(recording)

    # Hand the audio off to the worker via Redis: the API and worker are
    # separate pods with no shared filesystem. The Celery task reads the key
    # and deletes it when it finishes (success or failure). 30 minute TTL —
    # far longer than any task takes.
    from app.tasks.transcribe_call import transcribe_call_task, REDIS_AUDIO_KEY

    await _audio_redis.setex(REDIS_AUDIO_KEY.format(id=recording.id), 30 * 60, audio_bytes)

    transcribe_call_task.delay(str(recording.id))
    return recording


@router.get("/", response_model=list[CallRecordingRead])
async def list_call_recordings(
    session: DBSession,
    _user: CurrentUser,
    contact_id: Optional[UUID] = Query(default=None, description="Scope to a contact's recordings."),
    deal_id: Optional[UUID] = Query(default=None, description="Scope to a deal's recordings (AE deal recorder)."),
    limit: int = Query(default=50, le=200),
):
    """List recordings for a contact OR a deal, newest first. Used by the call
    drawer (contact) and the deal detail recorder (deal) to surface prior
    transcripts for context."""
    if contact_id is None and deal_id is None:
        raise HTTPException(400, "Provide contact_id or deal_id.")
    if contact_id is not None:
        await get_visible_contact(session, _user, contact_id)
    stmt = select(CallRecording).where(CallRecording.deleted_at.is_(None))
    if contact_id is not None:
        stmt = stmt.where(CallRecording.contact_id == contact_id)
    if deal_id is not None:
        stmt = stmt.where(CallRecording.deal_id == deal_id)
    stmt = stmt.order_by(CallRecording.created_at.desc()).limit(limit)
    result = await session.execute(stmt)
    return list(result.scalars().all())


@router.get("/{recording_id}", response_model=CallRecordingRead)
async def get_call_recording(
    recording_id: UUID,
    session: DBSession,
    _user: CurrentUser,
):
    """Poll a recording's transcription status."""
    recording = await _get_recording_for_user(session, _user, recording_id)
    return recording


class CallRecordingPatch(BaseModel):
    """Editable fields. All optional — send only what's changing."""
    transcript: Optional[str] = None
    ai_disposition: Optional[str] = None
    ai_summary: Optional[str] = None


@router.patch("/{recording_id}", response_model=CallRecordingRead)
async def update_call_recording(
    recording_id: UUID,
    payload: CallRecordingPatch,
    session: DBSession,
    _user: CurrentUser,
):
    """Rep-side corrections. Common case: Whisper misheard a name or
    product term — rep edits the transcript and saves. We do NOT re-run
    the AI classifier here; the rep is the source of truth at this point."""
    recording = await _get_recording_for_user(session, _user, recording_id, edit=True)

    if payload.transcript is not None:
        recording.transcript = payload.transcript
    if payload.ai_disposition is not None:
        recording.ai_disposition = payload.ai_disposition or None
    if payload.ai_summary is not None:
        recording.ai_summary = payload.ai_summary or None

    recording.updated_at = datetime.utcnow()
    await session.commit()
    await session.refresh(recording)
    return recording


@router.delete("/{recording_id}", status_code=204)
async def delete_call_recording(
    recording_id: UUID,
    session: DBSession,
    user: CurrentUser,
):
    """Soft-delete a recording: it disappears from the lists but the row is
    retained for audit, stamped with who deleted it and when."""
    recording = await _get_recording_for_user(session, user, recording_id, edit=True)
    if recording.deleted_at is None:
        now = datetime.utcnow()
        recording.deleted_at = now
        recording.deleted_by_id = user.id
        recording.updated_at = now
        await session.commit()
    return None


@router.post("/{recording_id}/retry", response_model=CallRecordingRead)
async def retry_call_recording(
    recording_id: UUID,
    session: DBSession,
    _user: CurrentUser,
):
    """Re-queue a failed transcription. Only works if the audio is still
    in Redis (30-min TTL from upload). After that, the rep has to
    re-record — the audio is genuinely gone by design."""
    recording = await _get_recording_for_user(session, _user, recording_id, edit=True)
    if recording.status != "failed":
        raise HTTPException(
            409,
            f"Retry is only valid for failed recordings (status={recording.status!r}).",
        )

    from app.tasks.transcribe_call import REDIS_AUDIO_KEY, transcribe_call_task

    # Confirm the audio is still around before bumping status — otherwise
    # we'd flip the row back to "transcribing" only to fail again immediately.
    if not await _audio_redis.exists(REDIS_AUDIO_KEY.format(id=recording.id)):
        raise HTTPException(
            410,
            "Audio expired (>30 min since upload). Please re-record the call.",
        )

    recording.status = "uploaded"
    recording.failure_reason = None
    recording.updated_at = datetime.utcnow()
    await session.commit()
    await session.refresh(recording)

    transcribe_call_task.delay(str(recording.id))
    return recording


# Kept around so import-by-name doesn't accidentally drop a status value.
_assert_known_statuses = {s for s in CALL_RECORDING_STATUSES}
