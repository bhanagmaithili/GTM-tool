"""A deal's email threads (synced from reps' inboxes) and its documents, read side.

Replying sends through the rep's own Gmail and uploads go through the classic
/api/v1 endpoints; these are the lists the deal page shows.
"""
from __future__ import annotations

import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import Integer, String, Text, column, select, table
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.mailboxes import privacy
from gtm.platform import account_check
from gtm.platform.types import UtcDatetime

_activities = table(
    "activities",
    column("id", UUID), column("deal_id", UUID), column("contact_id", UUID), column("type", String), column("source", String), column("content", Text),
    column("ai_summary", Text), column("email_message_id", String), column("email_subject", String), column("email_from", String),
    column("email_to", Text), column("email_cc", Text), column("created_at"), column("metadata", JSONB),
    column("email_bcc", Text), column("created_by_id", UUID), column("medium", String),
)  # fmt: skip
_documents = table(
    "deal_documents",
    column("id", UUID), column("deal_id", UUID), column("filename", String), column("content_type", String),
    column("size_bytes", Integer), column("uploaded_by_name", String), column("created_at"), column("source", String),
    column("drive_file_id", String), column("drive_web_view_link", Text), column("archived_at"), column("archived_by_name", String),
    column("offloaded_at"),
)  # fmt: skip
_sources = table(
    "deal_document_sources",
    column("document_id", UUID), column("kind", String), column("activity_id", UUID), column("from_addr", String), column("from_name", String),
    column("filename", String), column("at"), column("mailbox_user_id", UUID),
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


class DocumentSource(BaseModel):
    kind: Literal["email", "upload", "drive"]
    by: str | None = Field(description="Who sent the email, or who uploaded or linked it.")
    from_addr: str | None
    filename: str = Field(description="The name it had there; the same file can come under two names.")
    email_id: uuid.UUID | None = Field(description="The email it came on (an activity on this deal), to open it.")
    email_subject: str | None
    at: UtcDatetime


class DealDocument(BaseModel):
    id: uuid.UUID
    filename: str
    content_type: str | None
    size_bytes: int | None
    uploaded_by: str | None
    at: UtcDatetime
    drive_link: str | None = Field(description="Set for a Drive file linked by reference; open it in Drive.")
    from_email: bool = Field(description="It came from the deal's email, not an upload.")
    archived_at: UtcDatetime | None = None
    archived_by: str | None = None
    opens_from_gmail: bool = Field(False, description="An email attachment older than 180 days: its stored copy was taken out and it opens from Gmail.")
    sources: list[DocumentSource] = Field(description="Every email and upload it came from, newest first.")


def _intent(meta: dict[str, Any]) -> str | None:
    value = meta.get("intent_detected")
    if isinstance(value, dict):
        return value.get("summary") or value.get("label") or None
    return str(value) if value else None


async def email_threads(session: AsyncSession, deal_id: uuid.UUID, viewer: uuid.UUID | None = None) -> list[EmailThread]:
    """Messages from reps' connected inboxes and what the deal cycle sent, grouped by Gmail thread, newest thread first. Mail a sync filed here for another
    account's people stays in the data and doesn't show (``gtm.platform.account_check``). Only mail clearly mapped to the account, or that the ``viewer`` is on, is listed
    (gtm.modules.mailboxes.privacy)."""
    seen_by = await privacy.viewer(session, viewer)
    account = (await account_check.load(session, [deal_id]))[deal_id]
    query = (
        select(_activities)
        .where(_activities.c.deal_id == deal_id, _activities.c.source.in_(("personal_email_sync", "deal_cycle")), _activities.c.type == "email",
               privacy.emails_seen(_activities, seen_by))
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


async def documents(session: AsyncSession, deal_id: uuid.UUID, *, archived: bool = False, viewer: uuid.UUID | None = None) -> list[DealDocument]:
    """The deal's files, newest first: the current ones, or with ``archived`` the ones removed (which can be restored). A file that came only
    on email the ``viewer`` wasn't on isn't theirs to see (gtm.modules.mailboxes.privacy)."""
    seen_by = await privacy.viewer(session, viewer)
    kept = _documents.c.archived_at.isnot(None) if archived else _documents.c.archived_at.is_(None)
    rows = (await session.execute(select(_documents).where(_documents.c.deal_id == deal_id, kept).order_by(_documents.c.created_at.desc()))).all()
    seen: dict[uuid.UUID, list[DocumentSource]] = {row.id: [] for row in rows}
    private_only: set[uuid.UUID] = set()
    if seen:
        found = await session.execute(
            select(_sources, _activities.c.email_subject, _activities.c.metadata, _activities.c.email_from, _activities.c.email_to, _activities.c.email_cc,
                   _activities.c.email_bcc, _activities.c.created_by_id).outerjoin(_activities, _activities.c.id == _sources.c.activity_id)
            .where(_sources.c.document_id.in_(list(seen))).order_by(_sources.c.at.desc())
        )  # fmt: skip
        found = found.all()
        mapped = await privacy.mapped_emails(session, [source.activity_id for source in found])
        for source in found:
            if source.kind == "email" and not _email_seen(seen_by, source, mapped):
                private_only.add(source.document_id)
                continue
            seen[source.document_id].append(DocumentSource(
                kind=source.kind, by=source.from_name or source.from_addr, from_addr=source.from_addr, filename=source.filename,
                email_id=source.activity_id, email_subject=source.email_subject, at=source.at,
            ))  # fmt: skip
    return [
        DealDocument(
            id=row.id, filename=row.filename, content_type=row.content_type, size_bytes=row.size_bytes,
            uploaded_by=row.uploaded_by_name, at=row.created_at, drive_link=row.drive_web_view_link if row.drive_file_id else None,
            from_email=row.source == "email", archived_at=row.archived_at, archived_by=row.archived_by_name, opens_from_gmail=row.offloaded_at is not None,
            sources=seen[row.id],
        )  # fmt: skip
        for row in rows
        if not (row.id in private_only and not seen[row.id])
    ]


def _email_seen(seen_by: privacy.Viewer, source: Any, mapped: set[Any]) -> bool:
    """A file's email may be seen: it's clearly the account's (``mapped``), or the viewer is on it or it came from their mailbox."""
    if source.activity_id is None:
        return seen_by.user_id is not None and str(source.mailbox_user_id or "") == str(seen_by.user_id)
    return privacy.sees_email(seen_by, {"id": source.activity_id, "type": "email", "metadata": source.metadata, "created_by_id": source.created_by_id, "email_from": source.email_from,
                                        "email_to": source.email_to, "email_cc": source.email_cc, "email_bcc": source.email_bcc}, mapped)
