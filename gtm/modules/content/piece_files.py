"""Files on a piece (Phase 1, track E, slice E3): images and PDFs a person attaches (a LinkedIn image the founder downloads for HandPost, a cover image, a one-pager).

The bytes live in Postgres (``content_piece_files``): no blob store, no Drive write. Nothing here is ever sent anywhere: no file goes to Framer, LinkedIn or Brevo by itself; the person downloads it.
The type is decided by the file's own first bytes (never by its name or the browser's content type): PNG, JPEG, WebP or PDF. No SVG, no HTML, no GIF, no executable. 5 MB per file, 10 per piece.
"""
from __future__ import annotations

import hashlib
import re
import uuid
from urllib.parse import quote

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content.models import ContentPieceFileRecord as FileRow
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.platform.errors import Conflict, NotFound, Unprocessable
from gtm.platform.types import utc_now_naive

MAX_BYTES = 5 * 1024 * 1024
MAX_FILES = 10
_TYPES = {"image/png": ("image", "png"), "image/jpeg": ("image", "jpg"), "image/webp": ("image", "webp"), "application/pdf": ("pdf", "pdf")}
WRONG_TYPE = "Only a PNG, JPEG or WebP image or a PDF can be attached. This file is not one of those, whatever its name says."
TOO_BIG = "That file is over 5 MB. Make it smaller and try again."
TOO_MANY = f"A piece holds at most {MAX_FILES} files. Remove one first."
NOT_ON_FLOW = "Attachments are on the new content flow only."
EMPTY = "That file is empty."


def sniff(head: bytes) -> str | None:
    """The real content type from the first bytes, or None when it is not one of the four allowed."""
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    if head.startswith(b"%PDF-"):
        return "application/pdf"
    return None


def clean_name(raw: str | None, content_type: str) -> str:
    """A safe display name: no path, no control characters, and an extension that matches the real type."""
    name = re.sub(r"[\x00-\x1f\x7f\\/]+", " ", (raw or "").split("/")[-1].split("\\")[-1]).strip().strip(".")
    name = " ".join(name.split())[:200] or "file"
    ext = _TYPES[content_type][1]
    stem, dot, tail = name.rpartition(".")
    if dot and tail.lower() in {"png", "jpg", "jpeg", "webp", "pdf"} and stem:
        return f"{stem}.{ext}"
    return f"{name}.{ext}"


def disposition(row: FileRow) -> str:
    """Images open in the page; a PDF always downloads. The name is sent both ways so no browser guesses."""
    ascii_name = re.sub(r'[^A-Za-z0-9._ -]', "_", row.name)
    return f"{'inline' if row.kind == 'image' else 'attachment'}; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(row.name)}"


async def count_of(session: AsyncSession, piece_id: uuid.UUID) -> int:
    return int(await session.scalar(select(func.count()).select_from(FileRow).where(FileRow.piece_id == piece_id)) or 0)


async def counts(session: AsyncSession, piece_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    """Files per piece, one query for a whole list."""
    if not piece_ids:
        return {}
    rows = await session.execute(select(FileRow.piece_id, func.count()).where(FileRow.piece_id.in_(piece_ids)).group_by(FileRow.piece_id))
    return {pid: int(n) for pid, n in rows.all()}


async def listing(session: AsyncSession, piece_id: uuid.UUID) -> list[FileRow]:
    """The piece's files, oldest first, without their bytes."""
    cols = (FileRow.id, FileRow.piece_id, FileRow.name, FileRow.content_type, FileRow.kind, FileRow.size, FileRow.sha256, FileRow.uploaded_by_id, FileRow.uploaded_at)
    return list((await session.execute(select(*cols).where(FileRow.piece_id == piece_id).order_by(FileRow.uploaded_at, FileRow.id))).all())  # type: ignore[arg-type]


async def add(session: AsyncSession, piece: Piece, raw: bytes, filename: str | None, by_id: uuid.UUID) -> FileRow:
    """Check the bytes (size, real type, count) and keep them. Nothing is sent anywhere."""
    if not raw:
        raise Unprocessable(EMPTY)
    if len(raw) > MAX_BYTES:
        raise Unprocessable(TOO_BIG)
    content_type = sniff(raw[:16])
    if content_type is None:
        raise Unprocessable(WRONG_TYPE)
    if await count_of(session, piece.id) >= MAX_FILES:
        raise Conflict(TOO_MANY)
    row = FileRow(id=uuid.uuid4(), piece_id=piece.id, name=clean_name(filename, content_type), content_type=content_type, kind=_TYPES[content_type][0], size=len(raw),
                  sha256=hashlib.sha256(raw).hexdigest(), data=raw, uploaded_by_id=by_id, uploaded_at=utc_now_naive())
    session.add(row)
    piece.updated_at = utc_now_naive()
    await session.flush()
    return row


async def get(session: AsyncSession, piece_id: uuid.UUID, file_id: uuid.UUID) -> FileRow:
    row = await session.get(FileRow, file_id)
    if row is None or row.piece_id != piece_id:
        raise NotFound("That file isn't on this piece.")
    return row


async def remove(session: AsyncSession, piece: Piece, row: FileRow) -> None:
    if piece.cover_file_id == row.id:
        piece.cover_file_id = None
    await session.delete(row)
    piece.updated_at = utc_now_naive()


async def set_cover(session: AsyncSession, piece: Piece, file_id: uuid.UUID | None) -> None:
    """The cover image is one of the piece's own image files, or none."""
    if file_id is not None and (await get(session, piece.id, file_id)).kind != "image":
        raise Unprocessable("The cover has to be an image (PNG, JPEG or WebP), not a PDF.")
    piece.cover_file_id = file_id
    piece.updated_at = utc_now_naive()


async def drop_all(session: AsyncSession, piece_id: uuid.UUID) -> None:
    """Remove a piece's files by hand (the database also cascades when the piece row goes)."""
    await session.execute(update(Piece).where(Piece.id == piece_id).values(cover_file_id=None))
    await session.execute(delete(FileRow).where(FileRow.piece_id == piece_id))


async def usage(session: AsyncSession) -> tuple[int, int, int]:
    """(files, pieces with files, total bytes): so growth is visible to marketing admins."""
    n, pieces, total = (await session.execute(select(func.count(), func.count(func.distinct(FileRow.piece_id)), func.coalesce(func.sum(FileRow.size), 0)))).one()
    return int(n), int(pieces), int(total)
