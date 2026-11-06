"""Screenshots and screen recordings on a piece of feedback, so what was wrong can be seen, not described.

One file per request; at most 5 per item. A file's type comes from its first bytes, never from what the browser said, and it's served
back only as that type, never as a page. The bytes are deleted 90 days after the task is live or closed (``purge``); the row stays,
marked removed. Who sees them is who sees the board, as with a voice note.
"""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.feedback.models import FeedbackActivityRecord, FeedbackAttachmentRecord, FeedbackRecord
from gtm.modules.feedback.schemas import FeedbackAttachment
from gtm.modules.feedback.vocabulary import DUPLICATE, IGNORED, LIVE
from gtm.platform.errors import NotFound, Unprocessable

MAX_FILES = 5
MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_VIDEO_BYTES = 45 * 1024 * 1024
MAX_THUMBNAIL_BYTES = 150 * 1024
KEEP_FOR = timedelta(days=90)
# Anyone can add to what they just sent, for this long; the board's people any time.
SENDER_WINDOW = timedelta(minutes=30)
_a, _f = FeedbackAttachmentRecord, FeedbackRecord
_UNSAFE = re.compile(r"[^A-Za-z0-9._ -]+")


def sniff(data: bytes) -> tuple[str, str] | None:
    """(kind, content type) from the file's first bytes: png, jpg, webp, mp4, mov, webm. None for anything else."""
    head = data[:64]
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image", "image/png"
    if head.startswith(b"\xff\xd8\xff"):
        return "image", "image/jpeg"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image", "image/webp"
    if head[4:8] == b"ftyp":
        return "video", "video/quicktime" if head[8:12] == b"qt  " else "video/mp4"
    if head.startswith(b"\x1a\x45\xdf\xa3") and b"webm" in data[:64]:
        return "video", "video/webm"
    return None


def clean_name(name: str | None, content_type: str) -> str:
    """Letters, digits and a few marks only, so a name can't carry a path or a header."""
    kept = _UNSAFE.sub("", (name or "").rsplit("/", 1)[-1].rsplit("\\", 1)[-1]).strip(" .")[:100]
    return kept or ("screenshot" if content_type.startswith("image/") else "recording")


def view(row: FeedbackAttachmentRecord, has_thumbnail: bool) -> FeedbackAttachment:
    return FeedbackAttachment(id=row.id, kind=row.kind, filename=row.filename, content_type=row.content_type, size_bytes=row.size_bytes, has_thumbnail=has_thumbnail, removed=row.removed_at is not None)  # type: ignore[arg-type]


async def listed(session: AsyncSession, feedback_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[FeedbackAttachment]]:
    """Each item's attachments, oldest first, without their bytes. Whether one has a preview is read from the column's length, not its content."""
    if not feedback_ids:
        return {}
    rows = await session.execute(
        select(_a, (func.coalesce(func.length(_a.thumbnail), 0) > 0).label("has_thumbnail")).where(_a.feedback_id.in_(feedback_ids)).order_by(_a.created_at, _a.id)
    )
    found: dict[uuid.UUID, list[FeedbackAttachment]] = {}
    for row, has_thumbnail in rows.all():
        found.setdefault(row.feedback_id, []).append(view(row, bool(has_thumbnail)))
    return found


async def add(session: AsyncSession, feedback_id: uuid.UUID, sender_id: uuid.UUID | None, filename: str | None, data: bytes, thumbnail: bytes | None, now: datetime) -> FeedbackAttachment:
    """Checks the file, then keeps it. The caller has already decided this person may add to this item."""
    sniffed = sniff(data)
    if sniffed is None:
        raise Unprocessable("Attach a png, jpg or webp screenshot, or an mp4, webm or mov recording.")
    kind, content_type = sniffed
    limit = MAX_IMAGE_BYTES if kind == "image" else MAX_VIDEO_BYTES
    if len(data) > limit:
        raise Unprocessable(f"That {'screenshot' if kind == 'image' else 'recording'} is over {limit // (1024 * 1024)} MB. {'Crop it' if kind == 'image' else 'Record a shorter one'}, or attach something smaller.")
    if await session.scalar(select(func.count()).select_from(_a).where(_a.feedback_id == feedback_id, _a.removed_at.is_(None))) >= MAX_FILES:
        raise Unprocessable(f"An item can have {MAX_FILES} files. Remove one first.")
    preview = None
    if thumbnail and kind == "image" and len(thumbnail) <= MAX_THUMBNAIL_BYTES and sniff(thumbnail) and sniff(thumbnail)[0] == "image":  # type: ignore[index]
        preview = thumbnail
    row = _a(id=uuid.uuid4(), feedback_id=feedback_id, kind=kind, content_type=content_type, filename=clean_name(filename, content_type), size_bytes=len(data), data=data, thumbnail=preview,
             uploaded_by_id=sender_id, created_at=now)  # fmt: skip
    session.add(row)
    shown = view(row, preview is not None)
    await session.commit()
    return shown


async def get(session: AsyncSession, feedback_id: uuid.UUID, attachment_id: uuid.UUID, *, preview: bool = False) -> tuple[str, str, bytes]:
    """(content type, filename, bytes) of a file, or of its small preview."""
    column = _a.thumbnail if preview else _a.data
    found = (await session.execute(select(_a.content_type, _a.filename, _a.removed_at, column).where(_a.id == attachment_id, _a.feedback_id == feedback_id))).first()
    if found is None:
        raise NotFound("That attachment isn't here.")
    content_type, filename, removed_at, data = found
    if removed_at is not None or not data:
        raise NotFound("That attachment was removed 90 days after the task was finished.")
    return (sniff(data) or ("", content_type))[1] if preview else content_type, filename, bytes(data)


async def remove(session: AsyncSession, feedback_id: uuid.UUID, attachment_id: uuid.UUID, now: datetime) -> None:
    row = await session.scalar(select(_a).where(_a.id == attachment_id, _a.feedback_id == feedback_id))
    if row is None:
        raise NotFound("That attachment isn't here.")
    await session.delete(row)
    await session.commit()


async def may_add(session: AsyncSession, feedback_id: uuid.UUID, sender_id: uuid.UUID | None, on_the_board: bool, now: datetime) -> None:
    """The board's people any time, and the person who sent it for a short while after."""
    row = await session.get(_f, feedback_id)
    if row is None:
        raise NotFound("That feedback isn't here any more.")
    if on_the_board:
        return
    if sender_id is None or row.sender_id != sender_id or now - row.created_at > SENDER_WINDOW:
        raise NotFound("That feedback isn't here any more.")


async def purge(session: AsyncSession, now: datetime) -> int:
    """Deletes the bytes of what's attached to a task that went live, or was ignored or folded in, more than 90 days ago."""
    act = FeedbackActivityRecord
    closed = select(func.max(act.created_at)).where(act.feedback_id == _f.id, act.kind == "stage", act.to_stage == _f.stage).scalar_subquery()
    done_at = func.coalesce(_f.live_at, closed, _f.created_at)
    old = select(_f.id).where(_f.stage.in_((LIVE, IGNORED, DUPLICATE)), done_at < now - KEEP_FOR)
    result = await session.execute(update(_a).where(_a.feedback_id.in_(old), _a.removed_at.is_(None), or_(_a.data.is_not(None), _a.thumbnail.is_not(None))).values(data=None, thumbnail=None, removed_at=now))
    await session.commit()
    return result.rowcount or 0
