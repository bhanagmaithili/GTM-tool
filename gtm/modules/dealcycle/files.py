"""Files on a deal's draft (Rakesh, 12 Nov 2026): a rep editing a nudge can take an attachment off, add a file they upload, or pick one from the deal's files.

A deal file on a draft is {name, url, reason, document_id}. A Drive link goes in the body as a link, as the library's do. An uploaded or emailed file goes as a real
attachment when it sends. What the draft's list holds is exactly what goes. A file has to be on this deal, not archived and with its stored copy still there, which is
checked when it is added, when the rep approves, and again at the send. Together they stay under the same 25 MB the deal's files are held to (Gmail's own cap)."""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import DateTime, Integer, LargeBinary, String, Text, column, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.deals.documents import MAX_BYTES

_docs = table(
    "deal_documents",
    column("id", UUID(as_uuid=True)), column("deal_id", UUID(as_uuid=True)), column("filename", String), column("content_type", String), column("size_bytes", Integer),
    column("data", LargeBinary), column("source", String), column("drive_web_view_link", Text), column("archived_at", DateTime), column("offloaded_at", DateTime),
)  # fmt: skip
USER_REASON = "Added by you"


def keys(item: dict[str, Any]) -> set[str]:
    """What identifies an attachment: the deal file it is and its link, so a Drive file the agent proposes again as a bare link is still the one that was taken off."""
    return {str(item[name]) for name in ("document_id", "url") if item.get(name)}


def is_file(item: dict[str, Any]) -> bool:
    return bool(item.get("document_id"))


def _link_of(deal_id: uuid.UUID, document_id: uuid.UUID, row: Any) -> str:
    return row.drive_web_view_link if row.source == "drive" and row.drive_web_view_link else f"/api/v1/deals/{deal_id}/documents/{document_id}/download"


async def _row(session: AsyncSession, deal_id: uuid.UUID, raw: Any) -> Any | None:
    try:
        document_id = uuid.UUID(str(raw))
    except ValueError:
        return None
    return (await session.execute(select(_docs).where(_docs.c.id == document_id, _docs.c.deal_id == deal_id))).first()


def _why_not(row: Any | None) -> str | None:
    """Plain words for a file that can't go, else None."""
    if row is None:
        return "isn't on this deal"
    if row.archived_at is not None:
        return "was taken off the deal's files"
    if row.source != "drive" and row.data is None:
        return "no longer has its stored copy (email files are kept for 180 days)"
    if row.source != "drive" and len(row.data) > MAX_BYTES:
        return "is over 25 MB"
    return None


async def keep(session: AsyncSession, deal_id: uuid.UUID, items: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[str]]:
    """The deal files in a rep's list that may stay: on this deal, not archived, with their stored copy. Others come off, with a reason."""
    kept: list[dict[str, Any]] = []
    flags: list[str] = []
    for item in items:
        row = await _row(session, deal_id, item.get("document_id"))
        name = str(item.get("name") or (row.filename if row is not None else "") or "A file").strip()
        why = _why_not(row)
        if why:
            flags.append(f'"{name}" was taken off: it {why}.')
            continue
        kept.append({"name": row.filename, "url": _link_of(deal_id, row.id, row), "reason": str(item.get("reason") or USER_REASON).strip() or USER_REASON, "document_id": str(row.id)})
    return kept, flags


async def to_attach(session: AsyncSession, deal_id: uuid.UUID, attachments: list[dict[str, Any]] | None) -> tuple[list[tuple[str, str, bytes]], set[str]]:
    """The files that go as real attachments, and the document ids they cover, or a plain refusal before anything is sent. Re-read now, so a file taken off the deal since is never sent."""
    from gtm.integrations.google_workspace import GoogleError

    files: list[tuple[str, str, bytes]] = []
    covered: set[str] = set()
    total = 0
    for item in attachments or []:
        if not is_file(item):
            continue
        row = await _row(session, deal_id, item["document_id"])
        why = _why_not(row)
        if why:
            raise GoogleError(f'"{item.get("name") or "A file"}" {why}, so this can\'t go yet. Take it off the draft or add it again, then approve.')
        if row.source == "drive":
            continue  # a link, not a file
        total += len(row.data)
        files.append((row.filename, row.content_type or "application/octet-stream", bytes(row.data)))
        covered.add(str(row.id))
    if total > MAX_BYTES:
        raise GoogleError(f"The attached files add up to {total // (1024 * 1024)} MB and Gmail takes at most 25 MB in one email. Take one off the draft, then approve it again.")
    return files, covered
