"""A deal's documents, write side (spec 53.2): every file from the deal's email, plus what reps upload.

The same file on a deal is one row (by content hash) with every place it was seen in ``deal_document_sources``: each email it
came on, with the sender and the mailbox and message it can be fetched from again, and each upload. Mail is filed with no one's
approval. Removing a file archives it, and it can be restored; a file archived by a person stays archived when it comes again by
email (an event never overrides a person).

Rakesh, 4 Nov: 25 MB a file; logos and pasted images aren't documents; an email attachment's stored copy is taken out after 180
days (``offload``) and it then opens from Gmail; a rep's upload is never taken out.
"""
from __future__ import annotations

import hashlib
import logging
import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal, Protocol

from sqlalchemy import DateTime, Integer, LargeBinary, String, and_, column, exists, func, select, table, text, update
from sqlalchemy.dialects.postgresql import UUID, insert
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

MAX_BYTES = 25 * 1024 * 1024  # An upload or an email attachment (Gmail's own cap).
SMALL_IMAGE_BYTES = 20 * 1024  # An image smaller than this is a logo or an icon, not a document.
KEEP_STORED = timedelta(days=180)  # An email attachment's stored copy, after which it opens from Gmail.

Kind = Literal["email", "upload", "drive"]

_documents = table(
    "deal_documents",
    column("id", UUID), column("deal_id", UUID), column("filename", String), column("content_type", String), column("size_bytes", Integer),
    column("data", LargeBinary), column("source", String), column("uploaded_by_id", UUID), column("uploaded_by_name", String),
    column("created_at", DateTime), column("sha256", String), column("archived_at", DateTime), column("archived_by_id", UUID),
    column("archived_by_name", String), column("offloaded_at", DateTime),
)  # fmt: skip
_sources = table(
    "deal_document_sources",
    column("id", UUID), column("document_id", UUID), column("kind", String), column("activity_id", UUID), column("email_message_id", String),
    column("from_addr", String), column("from_name", String), column("filename", String), column("user_id", UUID), column("at", DateTime),
    column("mailbox_user_id", UUID), column("gmail_id", String), column("part_id", String),
)  # fmt: skip
# The partial unique indexes' predicates, as literal SQL exactly as migration 264 defines them. A bound parameter here (kind =
# $1) lets Postgres match the index only while it plans with the values; on a generic plan (a statement prepared and run 6+
# times on one connection, as the backfill does) ON CONFLICT finds no matching index and fails.
_HASHED = text("sha256 IS NOT NULL")
_FROM_EMAIL = text("kind = 'email'")


class Attached(Protocol):
    filename: str
    mime_type: str
    size: int
    attachment_id: str
    data: bytes | None
    inline: bool
    part_id: str


@dataclass(frozen=True)
class InGmail:
    """Where an email attachment can be fetched again: whose mailbox, which message, which part."""

    mailbox_user_id: uuid.UUID | None
    gmail_id: str | None
    part_id: str | None


def worth_keeping(attachment: Attached) -> bool:
    """A real file, not a logo or a picture pasted into the body."""
    image = attachment.mime_type.lower().startswith("image/")
    if image and (attachment.inline or 0 < attachment.size < SMALL_IMAGE_BYTES):
        return False
    return attachment.size <= MAX_BYTES


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


async def add_file(
    session: AsyncSession, deal_id: uuid.UUID, data: bytes, *, filename: str, content_type: str | None, kind: Kind, at: datetime,
    user_id: uuid.UUID | None = None, by_name: str | None = None, activity_id: uuid.UUID | None = None, email_message_id: str | None = None,
    from_addr: str | None = None, gmail: InGmail | None = None, now: datetime | None = None,
) -> tuple[uuid.UUID, bool]:
    """File ``data`` on the deal, or add this source to the row already there. Returns the document's id and whether it's new.

    An email attachment already past 180 days (a backfill) is filed without its stored copy, to open from Gmail."""
    digest = sha256(data)
    offloaded = kind == "email" and gmail is not None and now is not None and at < now - KEEP_STORED
    inserted = await session.scalar(
        insert(_documents).values(
            id=uuid.uuid4(), deal_id=deal_id, filename=filename[:500] or "unnamed", content_type=content_type, size_bytes=len(data),
            data=None if offloaded else data, offloaded_at=now if offloaded else None, source=kind, uploaded_by_id=user_id, uploaded_by_name=by_name,
            created_at=at, sha256=digest,
        ).on_conflict_do_nothing(index_elements=["deal_id", "sha256"], index_where=_HASHED).returning(_documents.c.id)
    )  # fmt: skip
    document_id = inserted or await session.scalar(select(_documents.c.id).where(_documents.c.deal_id == deal_id, _documents.c.sha256 == digest))
    where = gmail or InGmail(None, None, None)
    source = insert(_sources).values(
        id=uuid.uuid4(), document_id=document_id, kind=kind, activity_id=activity_id, email_message_id=email_message_id, from_addr=from_addr,
        from_name=by_name, filename=filename[:500] or "unnamed", user_id=user_id, at=at, mailbox_user_id=where.mailbox_user_id,
        gmail_id=where.gmail_id, part_id=where.part_id,
    )  # fmt: skip
    if kind == "email":
        source = source.on_conflict_do_nothing(index_elements=["document_id", "email_message_id"], index_where=_FROM_EMAIL)
    await session.execute(source)
    if not inserted and kind == "upload":
        # Uploading it again is a person asking for it back, and an upload is always kept stored.
        await restore(session, deal_id, document_id)
        await session.execute(update(_documents).where(_documents.c.id == document_id, _documents.c.data.is_(None)).values(data=data, offloaded_at=None))
    return document_id, inserted is not None  # type: ignore[return-value]


async def linked(session: AsyncSession, document_id: uuid.UUID, filename: str, user_id: uuid.UUID, by_name: str | None, at: datetime) -> None:
    """A Drive file linked by reference: no bytes and no hash, so it's never matched to another copy."""
    await session.execute(insert(_sources).values(id=uuid.uuid4(), document_id=document_id, kind="drive", filename=filename[:500], user_id=user_id, from_name=by_name, at=at))


async def from_email(
    session: AsyncSession, deal_ids: Iterable[uuid.UUID], attachments: Iterable[Attached], fetch: Callable[[str], bytes | None], *,
    activity_ids: dict[uuid.UUID, uuid.UUID], message_id: str, from_addr: str | None, from_name: str | None, at: datetime,
    mailbox_user_id: uuid.UUID | None = None, gmail_id: str | None = None, now: datetime | None = None,
) -> int:
    """The email's files on each deal it's filed on. A file that can't be fetched is logged and skipped (the backfill can pick
    it up again); the email is still filed."""
    added = 0
    for attachment in attachments:
        if not worth_keeping(attachment):
            continue
        try:
            data = attachment.data if attachment.data is not None else fetch(attachment.attachment_id)
        except Exception:
            logger.warning("deal documents: fetching %s on %s failed", attachment.filename, message_id, exc_info=True)
            continue
        if not data or len(data) > MAX_BYTES:
            continue
        for deal_id in deal_ids:
            _, new = await add_file(
                session, deal_id, data, filename=attachment.filename, content_type=attachment.mime_type, kind="email", at=at,
                by_name=from_name or from_addr, activity_id=activity_ids.get(deal_id), email_message_id=message_id, from_addr=from_addr,
                gmail=InGmail(mailbox_user_id, gmail_id or None, attachment.part_id or None), now=now,
            )  # fmt: skip
            added += new
    return added


async def archive(session: AsyncSession, deal_id: uuid.UUID, document_id: uuid.UUID, user_id: uuid.UUID, name: str | None, now: datetime) -> bool:
    done = await session.execute(
        update(_documents).where(_documents.c.id == document_id, _documents.c.deal_id == deal_id, _documents.c.archived_at.is_(None))
        .values(archived_at=now, archived_by_id=user_id, archived_by_name=name)
    )  # fmt: skip
    return bool(done.rowcount)  # type: ignore[attr-defined]


async def restore(session: AsyncSession, deal_id: uuid.UUID, document_id: uuid.UUID) -> bool:
    done = await session.execute(
        update(_documents).where(_documents.c.id == document_id, _documents.c.deal_id == deal_id, _documents.c.archived_at.isnot(None))
        .values(archived_at=None, archived_by_id=None, archived_by_name=None)
    )  # fmt: skip
    return bool(done.rowcount)  # type: ignore[attr-defined]


def _offloadable(now: datetime):
    """Stored email attachments past 180 days that came only by email (never uploaded) and that Gmail can give back."""
    uploaded = exists().where(_sources.c.document_id == _documents.c.id, _sources.c.kind == "upload")
    in_gmail = exists().where(
        _sources.c.document_id == _documents.c.id, _sources.c.kind == "email", _sources.c.mailbox_user_id.isnot(None), _sources.c.gmail_id.isnot(None)
    )  # fmt: skip
    return and_(_documents.c.source == "email", _documents.c.data.isnot(None), _documents.c.created_at < now - KEEP_STORED, ~uploaded, in_gmail)


@dataclass(frozen=True)
class OffloadCount:
    files: int
    bytes: int


async def offload(session: AsyncSession, now: datetime, *, apply: bool) -> OffloadCount:
    """Take out the stored copies of email attachments past 180 days (they open from Gmail after). Without ``apply``, only counts."""
    files, size = (await session.execute(select(func.count(), func.coalesce(func.sum(_documents.c.size_bytes), 0)).where(_offloadable(now)))).one()
    if apply and files:
        await session.execute(update(_documents).where(_offloadable(now)).values(data=None, offloaded_at=now))
    return OffloadCount(files=int(files), bytes=int(size))


async def gmail_sources(session: AsyncSession, document_id: uuid.UUID) -> list[InGmail]:
    """Where an offloaded file can be fetched from, newest email first."""
    rows = await session.execute(
        select(_sources.c.mailbox_user_id, _sources.c.gmail_id, _sources.c.part_id)
        .where(_sources.c.document_id == document_id, _sources.c.kind == "email", _sources.c.mailbox_user_id.isnot(None), _sources.c.gmail_id.isnot(None))
        .order_by(_sources.c.at.desc())
    )  # fmt: skip
    return [InGmail(*row) for row in rows]


def pick(attachments: Iterable[Attached], part_id: str | None, filename: str) -> Attached | None:
    """The attachment a source points at: by its part, else by its name."""
    found = list(attachments)
    return next((a for a in found if part_id and a.part_id == part_id), None) or next((a for a in found if a.filename == filename), None)
