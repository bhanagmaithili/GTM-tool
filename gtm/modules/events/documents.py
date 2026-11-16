"""An event's documents (quote, agreement, insurance, manual, floorplan, vendor order; only an agreement counts as the agreement), kept by reference to a Drive file. The CRM stores no bytes."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.events import vocabulary as v
from gtm.modules.events.models import EventDocumentRecord
from gtm.platform.errors import NotFound, Unprocessable


async def link(
    session: AsyncSession, event_id: uuid.UUID, *, kind: str, filename: str, url: str, drive_file_id: str | None, content_type: str | None, user_id: uuid.UUID | None, by_name: str | None, now: datetime, workspace: str = "sales",
) -> EventDocumentRecord:
    """The caller commits."""
    if kind not in v.DOC_KINDS:
        raise Unprocessable("A document is a quote, agreement, insurance, manual, floorplan or order.")
    if not url.lower().startswith("https://"):
        raise Unprocessable("Link the file in Drive (an https address).")
    if not filename.strip():
        raise Unprocessable("Name the file.")
    row = EventDocumentRecord(
        id=uuid.uuid4(), event_id=event_id, kind=kind, filename=filename.strip()[:500], content_type=content_type, drive_file_id=drive_file_id, drive_web_view_link=url.strip(),
        uploaded_by_id=user_id, uploaded_by_name=by_name, created_at=now, workspace=workspace,
    )  # fmt: skip
    session.add(row)
    await session.flush()
    return row


async def listing(session: AsyncSession, event_id: uuid.UUID, archived: bool = False) -> list[EventDocumentRecord]:
    query = select(EventDocumentRecord).where(EventDocumentRecord.event_id == event_id)
    query = query.where(EventDocumentRecord.archived_at.is_not(None) if archived else EventDocumentRecord.archived_at.is_(None))
    return list((await session.scalars(query.order_by(EventDocumentRecord.created_at))).all())


async def archive(session: AsyncSession, event_id: uuid.UUID, document_id: uuid.UUID, now: datetime, restore: bool = False) -> None:
    row = await session.get(EventDocumentRecord, document_id)
    if row is None or row.event_id != event_id:
        raise NotFound("That document doesn't exist.")
    row.archived_at = None if restore else now


async def has_agreement(session: AsyncSession, event_id: uuid.UUID) -> bool:
    return bool(await session.scalar(select(EventDocumentRecord.id).where(EventDocumentRecord.event_id == event_id, EventDocumentRecord.kind == "agreement", EventDocumentRecord.archived_at.is_(None)).limit(1)))
