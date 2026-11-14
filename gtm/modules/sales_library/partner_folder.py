"""The Partnerships Data room folder: a Google Drive folder whose files become Data room items for Partnerships.

Off until an admin pastes a folder in Settings, Sales Library: with no link nothing is read and nothing is made. Each file
becomes one item (scope partner, source drive) filed under the category its first subfolder names ("Decks/..."), else the one
its link usually goes in. A subfolder or file named with M3 or M5 gives the item that motion. Only the title and link follow
Drive afterwards: the category, who sees it, pins, descriptions, stages and tags stay as people set them. A file that leaves
the folder is hidden, and a read that fails or finds nothing never hides what's already there. Items people pasted by hand
are never touched.
"""
from __future__ import annotations

import logging
import re
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.integrations.google_workspace import FOLDER_MIME, DriveEntry, GoogleError, Workspace, file_id_of
from gtm.modules.library import links, scope
from gtm.modules.library.models import LibraryItemRecord
from gtm.modules.library.service import categories
from gtm.modules.sales_library.models import LibrarySettingsRecord

logger = logging.getLogger(__name__)

MAX_FILES = 500
SOURCE = "drive"
_MOTION = re.compile(r"(?<![A-Za-z0-9])(M[35])(?![A-Za-z0-9])", re.I)
_GOOGLE_KINDS = {
    "application/vnd.google-apps.document": "document", "application/vnd.google-apps.presentation": "presentation",
    "application/vnd.google-apps.spreadsheet": "spreadsheets",
}  # fmt: skip
_SKIP = ("application/vnd.google-apps.shortcut", FOLDER_MIME)


def url_of(entry: DriveEntry) -> str:
    kind = _GOOGLE_KINDS.get(entry.mime)
    return f"https://docs.google.com/{kind}/d/{entry.id}/edit" if kind else f"https://drive.google.com/file/d/{entry.id}/view"


def motion_of(path: str) -> str | None:
    found = _MOTION.search(path)
    return found.group(1).upper() if found else None


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()


def category_of(entry: DriveEntry, options: dict[str, str]) -> str | None:
    """The category named by the first subfolder (by label or value), else the one the link's kind usually goes in."""
    parts = entry.path.split("/")
    if len(parts) > 1 and (found := options.get(_norm(parts[0]))):
        return found
    known = set(options.values())
    guess = links.inspect(url_of(entry)).category
    return guess if guess in known else None


async def sync_folder(session: AsyncSession, google: Workspace, settings: LibrarySettingsRecord, now: datetime, *, by_id: Any = None) -> dict[str, Any]:
    """Read the folder and apply what changed. Returns the summary (or {"error": ...}); the caller's commit keeps it."""
    folder = file_id_of(settings.partner_folder_link)
    reader = settings.partner_folder_reader_id
    settings.partner_folder_checked_at = now
    if not settings.partner_folder_link:
        return {}
    if folder is None or reader is None:
        settings.partner_folder_error = "That isn't a Google Drive folder link." if folder is None else "Nobody's Google account can read the folder yet. Press Sync now to use yours."
        return {"error": settings.partner_folder_error}
    try:
        entries = [entry for entry in await google.list_folder(reader, folder) if entry.mime not in _SKIP]
    except GoogleError as error:
        settings.partner_folder_error = f"Google wouldn't open the folder: {error}"
        return {"error": settings.partner_folder_error}
    existing = {row.drive_file_id: row for row in (await session.scalars(select(LibraryItemRecord).where(LibraryItemRecord.drive_file_id.is_not(None)))).all()}
    if not entries and any(row.removed_at is None for row in existing.values()):
        # An empty read must not hide the whole folder.
        settings.partner_folder_error = "The folder looks empty, so nothing was removed. Check it is shared with the person who pasted the link."
        return {"error": settings.partner_folder_error}
    picklist = await categories(session)
    options = {**{_norm(option.value): option.value for option in picklist}, **{_norm(option.label): option.value for option in picklist}}
    fallback = next(iter(options.values()), "documentation")
    summary: dict[str, list[str]] = {"added": [], "changed": [], "removed": []}
    overflow = max(0, len(entries) - MAX_FILES)
    seen: set[str] = set()
    for entry in sorted(entries, key=lambda item: item.path)[:MAX_FILES]:
        seen.add(entry.id)
        url, title = url_of(entry), entry.name[:200]
        row = existing.get(entry.id)
        if row is None:
            motion = motion_of(entry.path)
            session.add(LibraryItemRecord(
                id=uuid.uuid4(), category=category_of(entry, options) or fallback, title=title, url=url, description=None, stages=[], tags=[], internal=False, pinned=False,
                uses=0, scope=scope.PARTNER, motion=motion, source=SOURCE, drive_file_id=entry.id, created_by_id=None, created_at=now, updated_at=now,
            ))  # fmt: skip
            summary["added"].append(title)
        elif row.removed_at is not None or (row.title, row.url) != (title, url):
            row.title, row.url, row.removed_at, row.updated_at = title, url, None, now
            summary["changed"].append(title)
    for file_id, row in existing.items():
        # With files left unread (over the limit) nothing can be called gone.
        if not overflow and file_id not in seen and row.removed_at is None and row.source == SOURCE:
            row.removed_at, row.updated_at = now, now
            summary["removed"].append(row.title)
    if overflow:
        summary["skipped"] = [f"{overflow} files over the {MAX_FILES} limit"]
    settings.partner_folder_summary = {**summary, "files": len(seen)}
    settings.partner_folder_synced_at, settings.partner_folder_error = now, None
    return summary
