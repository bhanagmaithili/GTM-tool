"""Reading the Data room for Zippy, so it knows what's inside the team's decks, docs and videos, not just their titles.

Each Data room item is a Google Sheet that lists assets (Decks and Collaterals, Demo Videos, the Knowledge Pool, Post
POC Documents, Client Impact Videos), or a single file. A sheet is read row by row, with each cell's link; each row
becomes an asset in team knowledge (gtm.modules.knowledge.dataroom): what the row says, plus the text of the file it
links to when that's a Doc, Slides, Sheet, PDF or Office file. Videos and web pages keep the row's words and their
link. Nothing is summarised, so there's no AI and no cost.

Google access: the connected Google account (with Drive) of whoever asked for the read, then whoever added the item,
then the admins', the first that can open each file. A file nobody can open keeps the row's words, so Zippy still
knows it exists. Unchanged files aren't downloaded again. Runs every 6 hours, and from the Data room page.
"""
from __future__ import annotations

import hashlib
import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.clients import data_room_google as google
from app.clients.google_drive import fetch_knowledge_file
from app.config import settings
from app.models.user import User
from app.models.user_email_connection import UserEmailConnection
from app.services.knowledge_sources import _as_drive, _has_drive, _modified
from app.services.text_extraction import extract_text
from gtm.modules.knowledge import dataroom

logger = logging.getLogger(__name__)

MAX_FILES = 150  # files downloaded per run; the rest wait for the next one
MAX_BYTES = 20 * 1024 * 1024
URL = re.compile(r"https?://[^\s<>\"')\]]+")
FILE_ID = re.compile(r"(?:/(?:document|presentation|spreadsheets|file|forms)/d/|[?&]id=)(?!e/)([\w-]{20,})")
PUBLISHED = re.compile(r"/spreadsheets/d/e/[\w-]+")
SHEET = re.compile(r"/spreadsheets/d/(?!e/)([\w-]{20,})")
TITLE_HEADER = re.compile(r"^(title|name|asset|document|doc|deck|video|topic|collateral|file|content|resource|item)s?\b", re.I)
SKIP_MIME = ("video/", "audio/", "image/", "application/zip", "application/vnd.google-apps.folder", "application/vnd.google-apps.form")
CANT_FIND = ("Zippy can't open this published sheet. In the Data room, paste the sheet's own link (Share → Copy link) instead of the "
             "published one, or make sure {accounts} can open it.")  # fmt: skip
NO_GOOGLE = "Nobody with access to Google Drive has connected their account (Settings → Connections), so Zippy can't read the Data room."


@dataclass
class Asset:
    remote_id: str
    title: str
    category: str
    url: Optional[str]
    words: str  # what the row says
    file_id: Optional[str] = None


@dataclass
class Run:
    counts: dict[str, int] = field(default_factory=lambda: {"items": 0, "assets": 0, "files_read": 0, "new": 0, "changed": 0, "problems": 0, "removed": 0})
    downloads: int = 0


def file_id_of(url: str | None) -> Optional[str]:
    match = FILE_ID.search(url or "")
    return match.group(1) if match else None


def _key(url: str) -> str:
    return "link:" + hashlib.sha1(url.encode()).hexdigest()[:20]


def assets_from_sheet(tabs: list[google.SheetTab], *, item_id: str, category: str) -> list[Asset]:
    """One asset per row that says something: its title, its link, and its cells as "Header: value" lines."""
    out: list[Asset] = []
    for tab in tabs:
        rows = [row for row in tab.rows if any(cell.text or cell.links for cell in row)]
        if not rows:
            continue
        first = rows[0]
        has_header = len(rows) > 1 and not any(cell.links for cell in first) and sum(bool(cell.text) for cell in first) >= 2
        header = [cell.text for cell in first] if has_header else []
        for index, row in enumerate(rows[1:] if has_header else rows):
            links = [link for cell in row for link in cell.links] + [u for cell in row for u in URL.findall(cell.text)]
            links = list(dict.fromkeys(links))
            named = [cell.text for i, cell in enumerate(row) if cell.text and i < len(header) and TITLE_HEADER.match(header[i]) and not URL.fullmatch(cell.text)]
            plain = [cell.text for cell in row if cell.text and not URL.fullmatch(cell.text)]
            title = (named or plain or [""])[0][:200]
            lines = [f"{header[i]}: {cell.text}" if i < len(header) and header[i] else cell.text for i, cell in enumerate(row) if cell.text]
            if not title and not links:
                continue
            words = "\n".join([f"{tab.title}" if tab.title and len(tabs) > 1 else "", *lines, *(f"Link: {u}" for u in links)]).strip()
            url = next((u for u in links if file_id_of(u)), links[0] if links else None)
            fid = file_id_of(url)
            remote = f"file:{fid}" if fid else _key(url) if url else f"row:{item_id}:{tab.title}:{index}"
            out.append(Asset(remote_id=remote, title=title or (url or "Data room item"), category=category, url=url, words=words, file_id=fid))
    return out


async def _connections(session: AsyncSession, first: list[UUID | None]) -> list[UserEmailConnection]:
    """Connected Google accounts that can read Drive: these people's first, then the admins'."""
    people = [p for p in dict.fromkeys(first) if p]
    admins = (await session.scalars(select(User.id).where(User.is_active.is_(True), User.role.in_(("ceo", "superadmin", "admin", "sales_head"))))).all()
    found: list[UserEmailConnection] = []
    for person in [*people, *[a for a in admins if a not in people]]:
        rows = (await session.scalars(select(UserEmailConnection).where(UserEmailConnection.user_id == person, UserEmailConnection.is_active.is_(True)))).all()
        found += [row for row in rows if _has_drive(row.token_data)]
    return found


async def _first(connections: list[UserEmailConnection], call: Callable[[dict], Awaitable[Any]]) -> tuple[Any, list[str]]:
    """The first account Google answers for (status 0), keeping refreshed tokens; and the accounts it refused."""
    refused: list[str] = []
    for connection in connections:
        try:
            result = await call(connection.token_data)
        except Exception:  # noqa: BLE001 - one account failing shouldn't stop the next from trying
            logger.exception("data room: Google call with %s failed", connection.email_address)
            continue
        if result.updated_token is not connection.token_data:
            connection.token_data = result.updated_token
        if result.status == 0:
            return result, refused
        refused.append(connection.email_address)
    return None, refused


def _google(**kw: Any) -> dict[str, Any]:
    return {"client_id": settings.gmail_client_id, "client_secret": settings.gmail_client_secret, **kw}


async def _read_file(session: AsyncSession, run: Run, asset: Asset, connections: list[UserEmailConnection], stored: Any) -> None:
    """The asset with its file's text, or with the row's words alone when the file can't or shouldn't be read."""
    content: Optional[str] = asset.words
    modified = None
    name = None
    if asset.file_id and run.downloads < MAX_FILES:
        meta, _ = await _first(connections, lambda token: google.file_meta(file_id=asset.file_id, **_google(token_data=token)))
        if meta is not None and not meta.mime_type.startswith(SKIP_MIME) and (meta.size or 0) <= MAX_BYTES:
            same_row = stored is not None and (stored.content or "").startswith(asset.words)
            known = _as_drive(stored.remote_modified_at) if same_row and stored.status == "ready" else None
            run.downloads += 1
            found, _ = await _first(connections, lambda token: fetch_knowledge_file(file_id=asset.file_id, known_modified=known, **_google(token_data=token)))
            if found is not None:
                name, modified = found.name, _modified(found.modified_time)
                if found.data is None:
                    content = None  # unchanged since the last read: keep the text
                else:
                    body = extract_text(found.data, found.mime_type, found.name).strip()
                    content = f"{asset.words}\n\n{body}" if body else asset.words
                run.counts["files_read"] += 1
    outcome = await dataroom.keep(session, remote_id=asset.remote_id, title=asset.title, category=asset.category, url=asset.url, content=content,
                                  modified_at=modified, file_name=name)  # fmt: skip
    run.counts[outcome] = run.counts.get(outcome, 0) + 1


async def _item_assets(session: AsyncSession, run: Run, item: Any, connections: list[UserEmailConnection]) -> list[Asset] | None:
    """The assets an item lists (a sheet), or the item itself as one asset (a file or a link). None when it can't be read."""
    url, category, item_id = item.embed_url or "", item.category or "", str(item.id)
    direct = SHEET.search(url)
    sheet_id = direct.group(1) if direct else None
    if PUBLISHED.search(url):
        # A published link isn't a file id: find the sheet in Drive by the item's name.
        found, refused = await _first(connections, lambda token: google.find_sheets_named(name=item.title, **_google(token_data=token)))
        sheet_id = found.files[0]["id"] if found else None
        if not sheet_id:
            await dataroom.keep(session, remote_id=f"item:{item_id}", title=item.title, category=category, url=url, content=None,
                                problem=CANT_FIND.format(accounts=" or ".join(refused) or "the team's connected accounts"))  # fmt: skip
            run.counts["problems"] += 1
            return None
    if sheet_id:
        sheet, refused = await _first(connections, lambda token: google.read_sheet(file_id=sheet_id, **_google(token_data=token)))
        if sheet is None:
            await dataroom.keep(session, remote_id=f"item:{item_id}", title=item.title, category=category, url=url, content=None,
                                problem=CANT_FIND.format(accounts=" or ".join(refused) or "the team's connected accounts"))  # fmt: skip
            run.counts["problems"] += 1
            return None
        return assets_from_sheet(sheet.tabs, item_id=item_id, category=category)
    words = "\n".join(part for part in [item.title, item.description or "", f"Link: {url}" if url else ""] if part)
    fid = file_id_of(url)
    return [Asset(remote_id=f"file:{fid}" if fid else _key(url) if url else f"item:{item_id}", title=item.title, category=category, url=url or None,
                  words=words, file_id=fid)]  # fmt: skip


async def read_data_room(session: AsyncSession, *, user_id: UUID | None = None) -> dict[str, int]:
    """Read every Data room item into team knowledge; returns what happened. Partnerships-only items are left out: team knowledge is Sales'."""
    run = Run()
    items = (await session.execute(text("SELECT id, category, title, embed_url, description, created_by_id FROM data_room_items WHERE scope <> 'partner' AND removed_at IS NULL ORDER BY created_at"))).all()
    stored = await dataroom.existing(session)
    seen: set[str] = set()
    whole = True  # every item was read, so whatever wasn't seen has really gone
    for item in items:
        connections = await _connections(session, [user_id, item.created_by_id])
        if not connections:
            await dataroom.keep(session, remote_id=f"item:{item.id}", title=item.title, category=item.category, url=item.embed_url, content=None, problem=NO_GOOGLE)
            run.counts["problems"] += 1
            seen.add(f"item:{item.id}")
            whole = False
            continue
        run.counts["items"] += 1
        assets = await _item_assets(session, run, item, connections)
        if assets is None:
            seen.add(f"item:{item.id}")
            whole = False
            continue
        for asset in assets:
            if asset.remote_id in seen:
                continue
            seen.add(asset.remote_id)
            run.counts["assets"] += 1
            await _read_file(session, run, asset, connections, stored.get(asset.remote_id))
    # A sheet that couldn't be read this time keeps what it listed last time.
    if whole:
        run.counts["removed"] = await dataroom.drop_missing(session, seen)
    else:
        # Only an item's own problem note goes once the item reads again; its assets stay.
        run.counts["removed"] = await dataroom.drop_missing(session, seen | {key for key in stored if not key.startswith("item:")})
    await session.commit()
    logger.info("data room read for Zippy: %s", run.counts)
    return run.counts
