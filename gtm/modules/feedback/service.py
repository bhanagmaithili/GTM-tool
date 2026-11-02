"""Saying what's wrong or missing, and the people who act on it.

Who acts on it is whoever the "Feedback received" rule names in Settings → Notifications: its email, its bell and the page
all follow that one list. A permission couldn't say this, as admin-level people hold every permission.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.feedback.models import FeedbackRecord
from gtm.modules.feedback.schemas import FeedbackChange, FeedbackCounts, FeedbackItem, FeedbackList, FeedbackStatus, FeedbackSummary
from gtm.modules.inbox.service import NOTIFICATIONS
from gtm.modules.notifications import events, service as notifications
from gtm.modules.notifications.models import NotificationRuleRecord
from gtm.modules.notifications.settings import clean_emails
from gtm.modules.notifications.vocabulary import FEEDBACK_RECEIVED
from gtm.modules.sourcing.models import CommentAudioRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.pagination import PageParams

RULE_KEY = "feedback_received"
BELL_KIND = "feedback_received"
PAGE_PATH = "/feedback"
MAX_TEXT = 10_000
MAX_PAGE = 500
_PREVIEW = 300
# A recording this old with no words never got transcribed: the worker lost it.
_TRANSCRIPT_GIVES_UP_AFTER = timedelta(hours=2)
_f = FeedbackRecord


async def _rule(session: AsyncSession) -> NotificationRuleRecord | None:
    return await session.scalar(select(NotificationRuleRecord).where(NotificationRuleRecord.key == RULE_KEY))


async def can_review(session: AsyncSession, actor: Actor) -> bool:
    """Named on the rule, and signed in as themselves: someone viewing as a reviewer doesn't get their page."""
    if actor.impersonated_by:
        return False
    rule = await _rule(session)
    return rule is not None and actor.email.lower() in clean_emails((rule.recipients or {}).get("emails"))


async def require_reviewer(session: AsyncSession, actor: Actor) -> None:
    if not await can_review(session, actor):
        raise Forbidden("This page is only for the people feedback goes to.")


async def _names(session: AsyncSession, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    wanted = {found for found in ids if found}
    if not wanted:
        return {}
    return dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_(wanted)))).tuples().all())


async def _tell(session: AsyncSession, row: FeedbackRecord, person: str, now: datetime) -> None:
    """The rule's people: a bell for each with an account, and the rule's email. Pausing the rule stops both."""
    rule = await _rule(session)
    if rule is None or not rule.enabled:
        return
    words = (row.text or "")[:_PREVIEW]
    said = "\n\n".join(part for part in (row.text, "Voice note: listen to it on the page. The words will be there in a minute or two." if row.audio_id else None) if part)
    emails = clean_emails((rule.recipients or {}).get("emails"))
    people = (await session.scalars(select(UserRecord.id).where(func.lower(UserRecord.email).in_(emails), UserRecord.is_active.is_(True)))).all() if emails else []
    for user_id in people:
        await session.execute(NOTIFICATIONS.insert().values(
            id=uuid.uuid4(), user_id=user_id, type=BELL_KIND, title=f"Feedback from {person}", body=words or "A voice note.", action_payload={"url": PAGE_PATH}, created_at=now, updated_at=now,
        ))  # fmt: skip
    await notifications.emit(session, FEEDBACK_RECEIVED, {"dedupe": f"feedback:{row.id}", "tokens": {"person": person, "page": events.crm_url(row.page) if row.page.startswith("/") else row.page, "words": said, "url": events.crm_url(PAGE_PATH)}}, now)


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
        id=uuid.uuid4(), sender_id=sender_id, viewing_as_id=actor.user_id if actor.impersonated_by else None, page=page.strip()[:MAX_PAGE] or "/", text=words, audio_id=audio_id, transcript_status="pending" if audio_id else None, status="new", created_at=now,
    )  # fmt: skip
    session.add(row)
    await session.flush()
    names = await _names(session, {sender_id, row.viewing_as_id})
    person = names.get(sender_id, "Someone")
    if row.viewing_as_id:
        person = f"{person} (viewing as {names.get(row.viewing_as_id, 'someone')})"
    await _tell(session, row, person, now)
    await session.commit()
    return row


async def summary(session: AsyncSession, actor: Actor) -> FeedbackSummary:
    if not await can_review(session, actor):
        return FeedbackSummary(can_review=False, new=0)
    return FeedbackSummary(can_review=True, new=await session.scalar(select(func.count()).select_from(_f).where(_f.status == "new")) or 0)


def _item(row: FeedbackRecord, names: dict[uuid.UUID, str]) -> FeedbackItem:
    return FeedbackItem(
        id=row.id, sender=names.get(row.sender_id) if row.sender_id else None, viewing_as=names.get(row.viewing_as_id) if row.viewing_as_id else None, page=row.page, text=row.text, has_audio=row.audio_id is not None, transcript=row.transcript,
        transcript_status=row.transcript_status, transcript_error=row.transcript_error, status=row.status, note=row.note, handled_by=names.get(row.handled_by_id) if row.handled_by_id else None, handled_at=row.handled_at, created_at=row.created_at,
    )  # fmt: skip


async def listing(session: AsyncSession, status: FeedbackStatus | None, paging: PageParams) -> FeedbackList:
    """Everything, newest first."""
    conditions = [_f.status == status] if status else []
    rows = (await session.scalars(select(_f).where(*conditions).order_by(_f.created_at.desc(), _f.id).limit(paging.limit).offset(paging.offset))).all()
    names = await _names(session, {person for row in rows for person in (row.sender_id, row.viewing_as_id, row.handled_by_id)})
    by_status = dict((await session.execute(select(_f.status, func.count()).group_by(_f.status))).tuples().all())
    counts = FeedbackCounts(new=by_status.get("new", 0), in_progress=by_status.get("in_progress", 0), done=by_status.get("done", 0))
    total = by_status.get(status, 0) if status else counts.new + counts.in_progress + counts.done
    return FeedbackList(items=[_item(row, names) for row in rows], total=total, limit=paging.limit, offset=paging.offset, counts=counts)


async def change(session: AsyncSession, actor: Actor, feedback_id: uuid.UUID, body: FeedbackChange, now: datetime) -> FeedbackItem:
    row = await session.get(_f, feedback_id)
    if row is None:
        raise NotFound("That feedback isn't here any more.")
    fields = body.model_fields_set
    if "status" in fields and body.status:
        row.status = body.status
    if "note" in fields:
        row.note = (body.note or "").strip() or None
    row.handled_by_id, row.handled_at = actor.user_id, now
    await session.commit()
    return _item(row, await _names(session, {row.sender_id, row.viewing_as_id, row.handled_by_id}))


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
