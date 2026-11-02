"""Giving feedback, for everyone, and what happens to a voice note. The board itself is ``board.py``, and who can use it is ``access.py``."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.feedback import access as board_access
from gtm.modules.feedback import board, tell
from gtm.modules.feedback.models import FeedbackRecord
from gtm.modules.feedback.schemas import FeedbackSummary
from gtm.modules.feedback.vocabulary import REVIEW
from gtm.modules.sourcing.models import CommentAudioRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import NotFound, Unprocessable
from gtm.platform.identity import UserRecord

MAX_TEXT = 10_000
MAX_PAGE = 500
# A recording this old with no words never got transcribed: the worker lost it.
_TRANSCRIPT_GIVES_UP_AFTER = timedelta(hours=2)
_f = FeedbackRecord


async def _names(session: AsyncSession, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    wanted = {found for found in ids if found}
    if not wanted:
        return {}
    return dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(wanted)))).tuples().all())


async def send(session: AsyncSession, actor: Actor, text: str | None, page: str, audio: bytes | None, content_type: str | None, now: datetime) -> FeedbackRecord:
    """Saved under the real person's name. Someone viewing as a rep is marked as doing so, and it never goes out as the rep."""
    words = (text or "").strip()[:MAX_TEXT] or None
    if not words and not audio:
        raise Unprocessable("Type something or record a voice note first.")
    sender_id = actor.impersonated_by or actor.user_id
    audio_id = None
    if audio:
        record = CommentAudioRecord(content_type=content_type or "audio/webm", size_bytes=len(audio), data=audio, uploaded_by_id=sender_id, created_at=now)
        session.add(record)
        await session.flush()
        audio_id = record.id
    row = _f(
        id=uuid.uuid4(), sender_id=sender_id, viewing_as_id=actor.user_id if actor.impersonated_by else None, page=page.strip()[:MAX_PAGE] or "/", text=words, audio_id=audio_id, transcript_status="pending" if audio_id else None, stage=REVIEW, created_at=now,
    )  # fmt: skip
    session.add(row)
    await session.flush()
    names = await _names(session, {sender_id, row.viewing_as_id})
    person = names.get(sender_id, "Someone")
    if row.viewing_as_id:
        person = f"{person} (viewing as {names.get(row.viewing_as_id, 'someone')})"
    await tell.received(session, row, person, now)
    await session.commit()
    return row


async def summary(session: AsyncSession, actor: Actor) -> FeedbackSummary:
    access = await board_access.access_of(session, actor)
    ai_read_on = access.see and (await board_access.load(session)).ai_read_enabled
    return FeedbackSummary(can_see=access.see, can_review=access.review, can_approve=access.approve, to_do=await board.to_do(session, access), ai_read_on=ai_read_on)


async def audio_of(session: AsyncSession, feedback_id: uuid.UUID) -> tuple[str, bytes]:
    found = (await session.execute(select(CommentAudioRecord.content_type, CommentAudioRecord.data).join(_f, _f.audio_id == CommentAudioRecord.id).where(_f.id == feedback_id))).first()
    if found is None:
        raise NotFound("This feedback has no recording.")
    return found[0], found[1]


async def audio_waiting(session: AsyncSession, now: datetime) -> list[uuid.UUID]:
    """Recordings to write out. One the worker has had for hours is given up on; the recording stays, and can still be played."""
    stale = (await session.scalars(select(_f.audio_id).where(_f.transcript_status == "pending", _f.created_at < now - _TRANSCRIPT_GIVES_UP_AFTER))).all()
    for audio_id in stale:
        await finish_transcript(session, audio_id, None, "This couldn't be written out. The recording is kept.")
    return list((await session.scalars(select(_f.audio_id).where(_f.transcript_status == "pending", _f.audio_id.is_not(None)))).all())


async def finish_transcript(session: AsyncSession, audio_id: uuid.UUID, text: str | None, error: str | None) -> int:
    """Put the words beside the recording. The recording stays either way."""
    said = (text or "").strip()
    rows = (await session.scalars(select(_f).where(_f.audio_id == audio_id, _f.transcript_status == "pending"))).all()
    for row in rows:
        if said:
            row.transcript, row.transcript_status = said, "done"
        else:
            row.transcript_status, row.transcript_error = "failed", error or "No speech was heard in this recording."
    await session.commit()
    return len(rows)
