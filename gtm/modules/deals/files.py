"""A deal's email threads (synced from reps' inboxes) and its documents, read side.

Replying sends through the rep's own Gmail and uploads go through the classic
/api/v1 endpoints; these are the lists the deal page shows.
"""
from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import Integer, String, Text, column, select, table
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.platform import account_check
from gtm.platform.types import UtcDatetime

_activities = table(
    "activities",
    column("id", UUID), column("deal_id", UUID), column("contact_id", UUID), column("type", String), column("source", String), column("content", Text),
    column("ai_summary", Text), column("email_message_id", String), column("email_subject", String), column("email_from", String),
    column("email_to", Text), column("email_cc", Text), column("created_at"), column("metadata", JSONB),
)  # fmt: skip
_documents = table(
    "deal_documents",
    column("id", UUID), column("deal_id", UUID), column("filename", String), column("content_type", String),
    column("size_bytes", Integer), column("uploaded_by_name", String), column("created_at"), column("source", String),
    column("drive_file_id", String), column("drive_web_view_link", Text),
)  # fmt: skip

PREVIEW = 300
THREAD_MESSAGES = 200


class EmailMessage(BaseModel):
    id: uuid.UUID
    message_id: str | None = Field(description="The RFC Message-ID, for threading a reply.")
    subject: str | None
    from_addr: str | None
    to_addrs: str | None
    cc_addrs: str | None
    preview: str | None
    body: str | None = Field(default=None, description="The whole email as synced, quoted history included; the page folds the history.")
    ai_summary: str | None
    intent: str | None = Field(description="What the AI read into it, e.g. a stage move the buyer agreed to.")
    at: UtcDatetime


class EmailThread(BaseModel):
    thread_id: str = Field(description="Gmail's thread id when known, for replying in the same thread.")
    subject: str | None
    synced_by: str | None = Field(description="Whose mailbox it came from.")
    latest_at: UtcDatetime
    messages: list[EmailMessage]


class DealDocument(BaseModel):
    id: uuid.UUID
    filename: str
    content_type: str | None
    size_bytes: int | None
    uploaded_by: str | None
    at: UtcDatetime
    drive_link: str | None = Field(description="Set for a Drive file linked by reference; open it in Drive.")


def _intent(meta: dict[str, Any]) -> str | None:
    value = meta.get("intent_detected")
    if isinstance(value, dict):
        return value.get("summary") or value.get("label") or None
    return str(value) if value else None


async def email_threads(session: AsyncSession, deal_id: uuid.UUID) -> list[EmailThread]:
    """Messages from reps' connected inboxes and what the deal cycle sent, grouped by Gmail thread, newest thread first. Mail a sync filed here for another
    account's people stays in the data and doesn't show (``gtm.platform.account_check``)."""
    account = (await account_check.load(session, [deal_id]))[deal_id]
    query = (
        select(_activities)
        .where(_activities.c.deal_id == deal_id, _activities.c.source.in_(("personal_email_sync", "deal_cycle")), _activities.c.type == "email")
        .order_by(_activities.c.created_at.desc())
    )
    rows = await account_check.first_kept(session, query, THREAD_MESSAGES, lambda r: account.mail_belongs(r.contact_id, r.email_from, r.email_to, r.email_cc))
    threads: dict[str, EmailThread] = {}
    for row in rows:
        meta = row.metadata if isinstance(row.metadata, dict) else {}
        key = str(meta.get("gmail_thread_id") or row.email_message_id or row.id)
        message = EmailMessage(
            id=row.id, message_id=row.email_message_id, subject=row.email_subject, from_addr=row.email_from,
            to_addrs=row.email_to, cc_addrs=row.email_cc, preview=(row.content or "")[:PREVIEW] or None, body=(row.content or "").strip() or None,
            ai_summary=row.ai_summary, intent=_intent(meta), at=row.created_at,
        )  # fmt: skip
        if key not in threads:
            threads[key] = EmailThread(thread_id=key, subject=row.email_subject, synced_by=meta.get("synced_by_email") or None, latest_at=row.created_at, messages=[])
        threads[key].messages.append(message)
    return list(threads.values())


async def documents(session: AsyncSession, deal_id: uuid.UUID) -> list[DealDocument]:
    rows = (await session.execute(select(_documents).where(_documents.c.deal_id == deal_id).order_by(_documents.c.created_at.desc()))).all()
    return [
        DealDocument(
            id=row.id, filename=row.filename, content_type=row.content_type, size_bytes=row.size_bytes,
            uploaded_by=row.uploaded_by_name, at=row.created_at, drive_link=row.drive_web_view_link if row.drive_file_id else None,
        )  # fmt: skip
        for row in rows
    ]
