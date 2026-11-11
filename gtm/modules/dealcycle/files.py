"""Files on a deal's draft (Rakesh, 12 Nov 2026): a rep editing a nudge can take an attachment off, add a file they upload, or pick one from the deal's files.

A deal file on a draft is {name, url, reason, document_id}. A Drive link goes in the body as a link, as the library's do. An uploaded or emailed file goes as a real
attachment when it sends. What the draft's list holds is exactly what goes. A file has to be on this deal, not archived and with its stored copy still there, which is
checked when it is added, when the rep approves, and again at the send. Together they stay under the same 25 MB the deal's files are held to (Gmail's own cap)."""
from __future__ import annotations

import uuid
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import DateTime, Integer, LargeBinary, String, Text, column, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.google_workspace import Workspace, file_id_of
from gtm.modules.dealcycle import guards, shared_copies
from gtm.modules.dealcycle.models import DealDocumentRecord
from gtm.modules.deals.documents import MAX_BYTES

_docs = table(
    "deal_documents",
    column("id", UUID(as_uuid=True)), column("deal_id", UUID(as_uuid=True)), column("filename", String), column("content_type", String), column("size_bytes", Integer),
    column("data", LargeBinary), column("source", String), column("drive_file_id", String), column("drive_web_view_link", Text), column("archived_at", DateTime), column("offloaded_at", DateTime),
)  # fmt: skip
USER_REASON = "Added by you"
_DRIVE_HOSTS = ("docs.google.com", "drive.google.com")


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


def _drive_id(item: dict[str, Any]) -> str | None:
    """The Drive file a link item points at. A folder, a published form or a video link has none that can be attached."""
    url = urlparse(str(item.get("url") or ""))
    return file_id_of(item["url"]) if url.hostname in _DRIVE_HOSTS and "/folders/" not in url.path else None


async def to_attach(
    session: AsyncSession, deal_id: uuid.UUID, attachments: list[dict[str, Any]] | None, google: Workspace | None = None, user_id: uuid.UUID | None = None,
    left: list[tuple[str, dict[str, Any]]] | None = None,
) -> tuple[list[tuple[str, str, bytes]], set[str]]:
    """The files that go as real attachments, and what they cover (document ids and links), or a plain refusal before anything is sent. Re-read now, so a file taken off the deal since is never sent.

    With ``google`` (at the send), a Drive file the rep can read also goes as bytes when it fits in what is left of the 25 MB, a Google Doc, Sheet or Slides file as a PDF. One that can't
    (not theirs to read, too big, a folder) stays a link."""
    from gtm.integrations.google_workspace import GoogleError

    files: list[tuple[str, str, bytes]] = []
    covered: set[str] = set()
    from_drive: list[tuple[str, dict[str, Any], str | None]] = []
    total = 0
    for item in attachments or []:
        if not is_file(item):
            if file_id := _drive_id(item):
                from_drive.append((file_id, item, None))
            continue
        row = await _row(session, deal_id, item["document_id"])
        why = _why_not(row)
        if why:
            raise GoogleError(f'"{item.get("name") or "A file"}" {why}, so this can\'t go yet. Take it off the draft or add it again, then approve.')
        if row.source == "drive":
            if file_id := row.drive_file_id or _drive_id({"url": row.drive_web_view_link}):
                from_drive.append((file_id, item, str(row.id)))
            continue  # else a link, not a file
        total += len(row.data)
        files.append((row.filename, row.content_type or "application/octet-stream", bytes(row.data)))
        covered.add(str(row.id))
    if total > MAX_BYTES:
        raise GoogleError(f"The attached files add up to {total // (1024 * 1024)} MB and Gmail takes at most 25 MB in one email. Take one off the draft, then approve it again.")
    done: set[str] = set()
    for file_id, item, document_id in from_drive if google is not None and user_id is not None else []:
        if file_id in done:
            continue
        blob = await google.fetch_for_attach(user_id, file_id, MAX_BYTES - total)
        if blob is None:
            if left is not None:
                left.append((file_id, item))  # still a link: the caller may make a shared copy of it
            continue
        done.add(file_id)
        total += len(blob.data)
        files.append((blob.name, blob.mime, blob.data))
        covered.update(one for one in (document_id, item.get("url")) if one)
    return files, covered


async def set_list(session: AsyncSession, row: Any, deal_id: uuid.UUID, raw: list[Any]) -> None:
    """A rep's edited list becomes the draft's attachments: this list is exactly what goes, and what they took off stays off (a later run or a regenerate doesn't put it back; adding it again lifts that)."""
    made_here = frozenset(url for url in (await session.scalars(select(DealDocumentRecord.url).where(DealDocumentRecord.deal_id == deal_id, DealDocumentRecord.url.is_not(None)))).all())
    wanted = [item for item in raw if isinstance(item, dict)]
    links, flags = await guards.clean_attachments(session, [item for item in wanted if not is_file(item)], made_here=made_here)
    held, file_flags = await keep(session, deal_id, [item for item in wanted if is_file(item)])
    before = {one for item in row.attachments or [] for one in keys(item)}
    row.attachments = [*links, *held]
    now_on = {one for item in row.attachments for one in keys(item)}
    row.removed_attachments = sorted(({*(row.removed_attachments or []), *(before - now_on)}) - now_on)
    row.flags = list(dict.fromkeys([*(row.flags or []), *flags, *file_flags]))


def with_links(row: Any, attached: set[str] = frozenset(), swap: dict[str, str] | None = None) -> str:
    # What the body already links to isn't listed again, and a file that goes as a real attachment isn't a link. ``swap`` puts a shared copy's link where the original's was.
    links = [f"- [{item.get('name')}]({(swap or {}).get(item['url'], item['url'])})" for item in row.attachments or [] if item.get("url") and item["url"] not in (row.body or "") and str(item.get("document_id") or "") not in attached and item["url"] not in attached]
    text = f"{row.body or ''}\n\n" + "\n".join(links) if links else (row.body or "")
    return text if not swap else shared_copies.swapped(text, swap)
