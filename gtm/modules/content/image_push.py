"""Put a piece's own images on a platform for a draft (P1 images): the port between a draft click and Framer / Brevo.

``push(session, piece_id, text, platform, steps, cached)`` finds the ``crm-file:`` references in ``text``, uploads each file the platform does not already have (same file twice, or again on
Update draft = ONE upload: the cache is the draft row's ``details['image_links']``, keyed ``<platform>:<sha256>``), and returns the text with each reference swapped for the platform's https
address, plus the cache. Only the PUSHED copy changes: the piece keeps its references. No ``crm-file`` reference in the text = the text comes back as it was and nothing is called.
The steps are ``async`` uploads (Framer: (bytes, name, content type) -> https url; Brevo: (the Framer https url, name) -> gallery url, because Brevo only fetches a public address); the real ones are FramerMedia and BrevoMedia, tests use fakes.

Safety: a file that is not on the piece, not an image, an upload that fails, or an answer that is not an https address = nothing is pushed: ONE plain sentence (the image, the reason, 'nothing was sent').
"""
from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import image_refs
from gtm.modules.content.models import ContentPieceFileRecord as FileRow
from gtm.modules.content.tool_publish import ToolSaysNo

Upload = Callable[..., Awaitable[str]]
WORDS = {"framer": "Framer", "brevo": "Brevo"}


def _no(name: str, platform: str, why: str) -> ToolSaysNo:
    return ToolSaysNo(f"The image {name} could not be put in {WORDS.get(platform, platform)}: {why}. Nothing was sent.")


def _usable(url: object) -> bool:
    return isinstance(url, str) and url.startswith("https://") and not any(c.isspace() or c in "()<>\"'" for c in url)


async def _hops(row: FileRow, platform: str, steps: list[tuple[str, Upload]], cache: dict[str, str]) -> str:
    """The file's address on ``platform``: each step runs once per file (its address is cached under ``<step platform>:<sha256>``); the first takes (bytes, name, content type), each next takes (the address before it, name)."""
    url = ""
    for n, (step, upload) in enumerate(steps):
        key = f"{step}:{row.sha256}"
        if key not in cache:
            try:
                got = await (upload(bytes(row.data), row.name, row.content_type) if n == 0 else upload(url, row.name))
            except ToolSaysNo as error:
                raise _no(row.name, step, str(error).rstrip(".")) from None
            except Exception:  # noqa: BLE001 - whatever the platform or the helper did, the person gets one plain sentence and no draft
                raise _no(row.name, step, f"{WORDS.get(step, step)} did not accept it") from None
            if not _usable(got):
                raise _no(row.name, step, f"{WORDS.get(step, step)} did not give back a usable address")
            cache[key] = got
        url = cache[key]
    return url


async def push(session: AsyncSession, piece_id: uuid.UUID, text: str, platform: str, steps: list[tuple[str, Upload]] | None, cached: dict[str, Any] | None = None) -> tuple[str, dict[str, str]]:
    """``steps``: the uploads to run in order, the last one being ``platform`` itself (Framer: [framer]; Brevo: [framer, brevo], because Brevo only fetches a public address)."""
    wanted = image_refs.found(text)
    cache = {str(k): str(v) for k, v in (cached or {}).items()}
    if not wanted:
        return text, cache
    rows = {r.id: r for r in (await session.scalars(select(FileRow).where(FileRow.piece_id == piece_id, FileRow.id.in_(wanted)))).all()}
    links: dict[uuid.UUID, str] = {}
    for file_id in wanted:
        row = rows.get(file_id)
        if row is None:
            raise _no(str(file_id)[:8], platform, "it is not one of this piece's files any more")
        if row.kind != "image":
            raise _no(row.name, platform, "it is not an image")
        if not steps:
            raise _no(row.name, platform, "this connection cannot upload images")
        links[file_id] = await _hops(row, platform, steps, cache)
    return image_refs.swap(text, links), cache


async def words_for(session: AsyncSession, piece_id: uuid.UUID, text: str) -> str:
    """The text for anywhere a reference would show as raw characters (a mail or LinkedIn draft, copied text): each becomes [image: name]."""
    wanted = image_refs.found(text)
    if not wanted:
        return text
    names = {r.id: r.name for r in (await session.execute(select(FileRow.id, FileRow.name).where(FileRow.piece_id == piece_id, FileRow.id.in_(wanted)))).all()}
    return image_refs.to_words(text, names)
