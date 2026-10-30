"""Team knowledge sources: who may change them, adding and editing them, and storing what the legacy app fetches."""
from __future__ import annotations

import base64
import binascii
import uuid
from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.knowledge import text
from gtm.modules.knowledge.models import ChunkRecord, SourceRecord
from gtm.modules.knowledge.schemas import (
    KnowledgeBriefWrite,
    KnowledgeLibrary,
    KnowledgePdfUpload,
    KnowledgeSource,
    KnowledgeSourceCreate,
    KnowledgeSourceDetail,
    KnowledgeSourceUpdate,
)
from gtm.modules.knowledge.vocabulary import AUDIENCES, ENTITY
from gtm.platform import picklists
from gtm.platform.auth import Actor
from gtm.platform.errors import Forbidden, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef

BRIEF_BUDGET = 24_000  # characters (about 6k tokens) of standing brief each person's Zippy reads
DIRECT_BRIEF = 6_000  # a source this short is its own brief
MAX_PDF = 15 * 1024 * 1024
MIN_TEXT = 20
PREVIEW = 4_000


def can_edit(actor: Actor) -> bool:
    return actor.can("manage_knowledge") and not actor.impersonated_by


def require_editor(actor: Actor) -> None:
    if actor.impersonated_by:
        raise Forbidden("Viewing as someone else is read-only.")
    if not actor.can("manage_knowledge"):
        raise Forbidden("Admins and whoever manages the team change team knowledge.")


def audiences(actor: Actor) -> frozenset[str]:
    """Whose material a person's Zippy reads: everyone's, plus their role's; leadership reads it all."""
    if actor.can("manage_knowledge") or actor.can("view_team_scorecards"):
        return frozenset(AUDIENCES)
    if actor.role in ("sdr", "agency"):
        return frozenset({"everyone", "sdr"})
    if actor.role == "ae":
        return frozenset({"everyone", "ae"})
    return frozenset({"everyone"})


def can_see(actor: Actor, row: SourceRecord) -> bool:
    """A source is only for its audience: the page shows a person the same sources their Zippy reads."""
    return bool(audiences(actor) & set(row.audience or []))


def _audience(values: list[str]) -> list[str]:
    picked = [value for value in AUDIENCES if value in values]
    return ["everyone"] if "everyone" in picked else picked


def _now() -> datetime:
    return datetime.now(UTC)


async def _kind(session: AsyncSession, kind: str) -> str:
    if kind not in {option.value for option in await picklists.options(session, ENTITY, "kind")}:
        raise Unprocessable("Pick one of the kinds in the list.")
    return kind


def _refresh_direct_brief(row: SourceRecord) -> None:
    """A short source is its own brief; once it's too long for that, it needs a summary or a hand-written brief."""
    if len(row.content) <= DIRECT_BRIEF:
        if row.brief_by in (None, "text"):
            row.brief, row.brief_by, row.brief_hash = (row.content, "text", row.content_hash) if row.content else (None, None, None)
    elif row.brief_by == "text":
        row.brief = row.brief_by = row.brief_hash = None


async def _set_content(session: AsyncSession, row: SourceRecord, raw: str) -> bool:
    """Store the document's text and cut it into passages again; False when nothing changed."""
    body = text.clean(raw)
    stamp = text.digest(body)
    if stamp == row.content_hash:
        return False
    row.content, row.content_hash = body, stamp
    await session.execute(delete(ChunkRecord).where(ChunkRecord.source_id == row.id))
    for seq, passage in enumerate(text.passages(body)):
        session.add(ChunkRecord(source_id=row.id, seq=seq, heading=passage.heading, body=passage.body))
    _refresh_direct_brief(row)
    return True


def _view(row: SourceRecord, people: dict[uuid.UUID, str]) -> KnowledgeSource:
    return KnowledgeSource(
        id=row.id, title=row.title, kind=row.kind, audience=row.audience, mode=row.mode, origin=row.origin, url=row.url,
        file_name=row.file_name, status=row.status, error=row.error, words=text.words(row.content), synced_at=row.synced_at,
        remote_modified_at=row.remote_modified_at, has_brief=bool(row.brief), brief_by=row.brief_by,
        brief_stale=bool(row.brief and row.brief_by != "text" and row.brief_hash != row.content_hash), brief_chars=len(row.brief or ""),
        added_by=PersonRef(id=row.added_by_id, name=people[row.added_by_id]) if row.added_by_id in people else None,
        updated_at=row.updated_at,
    )  # fmt: skip


async def _people(session: AsyncSession, rows: list[SourceRecord]) -> dict[uuid.UUID, str]:
    ids = {row.added_by_id for row in rows if row.added_by_id}
    if not ids:
        return {}
    return {u.id: u.name or u.email for u in await session.scalars(select(UserRecord).where(UserRecord.id.in_(ids)))}


async def get_source(session: AsyncSession, source_id: uuid.UUID) -> SourceRecord:
    row = await session.get(SourceRecord, source_id)
    if row is None:
        raise NotFound("That source doesn't exist, or it was removed.")
    return row


async def view(session: AsyncSession, row: SourceRecord) -> KnowledgeSource:
    return _view(row, await _people(session, [row]))


def brief_used(rows: list[SourceRecord]) -> dict[str, int]:
    """Characters of standing brief each audience gets, before the budget cuts in."""
    used = dict.fromkeys(AUDIENCES, 0)
    for row in rows:
        if row.mode != "always" or row.status == "pending" or not row.brief:
            continue
        for audience in AUDIENCES:
            if audience == "leadership" or "everyone" in row.audience or audience in row.audience:
                used[audience] += len(row.brief)
    return used


async def library(session: AsyncSession, actor: Actor) -> KnowledgeLibrary:
    # The Data room's files are read by themselves (gtm.modules.knowledge.dataroom) and shown on the Data room page, not here.
    query = select(SourceRecord).where(SourceRecord.origin != "dataroom").order_by(SourceRecord.created_at.desc())
    rows = [row for row in await session.scalars(query) if can_see(actor, row)]
    people = await _people(session, rows)
    return KnowledgeLibrary(
        items=[_view(row, people) for row in rows], can_edit=can_edit(actor), kinds=await picklists.options(session, ENTITY, "kind"),
        brief_budget=BRIEF_BUDGET, brief_used=brief_used(rows), direct_brief_limit=DIRECT_BRIEF,
    )  # fmt: skip


async def detail(session: AsyncSession, actor: Actor, source_id: uuid.UUID) -> KnowledgeSourceDetail:
    row = await get_source(session, source_id)
    if not can_see(actor, row):
        raise NotFound("That source doesn't exist, or it was removed.")
    base = await view(session, row)
    return KnowledgeSourceDetail(**base.model_dump(), brief=row.brief, preview=row.content[:PREVIEW], text=row.content if row.origin == "text" else None)


def _new(actor: Actor, title: str, kind: str, audience: list[str], mode: str, origin: str) -> SourceRecord:
    return SourceRecord(id=uuid.uuid4(), title=title.strip(), kind=kind, audience=_audience(audience), mode=mode, origin=origin,
                        content="", added_by_id=actor.user_id, updated_by_id=actor.user_id, updated_at=_now())  # fmt: skip


async def create(session: AsyncSession, actor: Actor, body: KnowledgeSourceCreate) -> KnowledgeSource:
    require_editor(actor)
    row = _new(actor, body.title, await _kind(session, body.kind), body.audience, body.mode, body.origin)
    if body.origin == "text":
        if len(text.clean(body.text or "")) < MIN_TEXT:
            raise Unprocessable("Paste the document's text: at least a sentence.")
        session.add(row)
        await session.flush()
        await _set_content(session, row, body.text or "")
        row.status, row.synced_at = "ready", _now()
    else:
        file_id = text.google_file(body.url or "")
        if not file_id:
            raise Unprocessable("That isn't a Google Docs, Sheets, Slides or Drive link.")
        row.url, row.remote_id, row.status = (body.url or "").strip(), file_id, "pending"
        session.add(row)
    await session.commit()
    return await view(session, row)


async def create_pdf(session: AsyncSession, actor: Actor, body: KnowledgePdfUpload) -> KnowledgeSource:
    require_editor(actor)
    row = _new(actor, body.title, await _kind(session, body.kind), body.audience, body.mode, "pdf")
    try:
        data = base64.b64decode(body.data, validate=True)
    except (binascii.Error, ValueError) as error:
        raise Unprocessable("The file didn't arrive in one piece. Try uploading it again.") from error
    if len(data) > MAX_PDF:
        raise Unprocessable("That PDF is over 15 MB. Upload a smaller one, or paste its text.")
    try:
        content = text.pdf_text(data)
    except Exception as error:  # noqa: BLE001 - any parser failure means the same thing to the person
        raise Unprocessable("That file isn't a PDF the CRM can read.") from error
    if len(content) < MIN_TEXT:
        raise Unprocessable("This PDF has no text in it (it may be a scan). Paste its text instead.")
    row.file_name = body.file_name.strip()[:255]
    session.add(row)
    await session.flush()
    await _set_content(session, row, content)
    row.status, row.synced_at = "ready", _now()
    await session.commit()
    return await view(session, row)


async def update(session: AsyncSession, actor: Actor, source_id: uuid.UUID, body: KnowledgeSourceUpdate) -> KnowledgeSource:
    require_editor(actor)
    row = await get_source(session, source_id)
    if body.title is not None:
        row.title = body.title.strip()
    if body.kind is not None:
        row.kind = await _kind(session, body.kind)
    if body.audience is not None:
        row.audience = _audience(body.audience)
    if body.mode is not None:
        row.mode = body.mode
    if body.text is not None:
        if row.origin != "text":
            raise Unprocessable("Only pasted text is edited here. Change the Google file itself, or upload the PDF again.")
        if len(text.clean(body.text)) < MIN_TEXT:
            raise Unprocessable("Paste the document's text: at least a sentence.")
        if await _set_content(session, row, body.text):
            row.synced_at = _now()
    row.updated_by_id, row.updated_at = actor.user_id, _now()
    await session.commit()
    return await view(session, row)


async def remove(session: AsyncSession, actor: Actor, source_id: uuid.UUID) -> None:
    require_editor(actor)
    await session.delete(await get_source(session, source_id))
    await session.commit()


async def set_brief(session: AsyncSession, actor: Actor, source_id: uuid.UUID, body: KnowledgeBriefWrite) -> KnowledgeSource:
    """A brief written by hand: free, and kept until someone changes it (it's flagged when the source changes)."""
    require_editor(actor)
    row = await get_source(session, source_id)
    brief = text.clean(body.brief)
    if brief:
        row.brief, row.brief_by, row.brief_hash = brief, "person", row.content_hash
    else:
        row.brief = row.brief_by = row.brief_hash = None
        _refresh_direct_brief(row)
    row.updated_by_id, row.updated_at = actor.user_id, _now()
    await session.commit()
    return await view(session, row)


# What the legacy app calls: it fetches Google files with the adding person's connected account.


async def google_sources(session: AsyncSession, source_id: uuid.UUID | None = None) -> list[SourceRecord]:
    query = select(SourceRecord).where(SourceRecord.origin == "google").order_by(SourceRecord.created_at)
    return list(await session.scalars(query.where(SourceRecord.id == source_id) if source_id else query))


async def store_fetched(session: AsyncSession, source_id: uuid.UUID, content: str | None, modified_at: datetime | None) -> bool:
    """Save a fetch: new text (``None`` when Google says the file hasn't changed). True when the text changed."""
    row = await session.get(SourceRecord, source_id)
    if row is None:
        return False
    changed = False
    if content is not None:
        if len(text.clean(content)) < MIN_TEXT:
            return await store_problem(session, source_id, "The file is empty, or the CRM can't read its text. Paste the text instead.")
        changed = await _set_content(session, row, content)
    row.status, row.error, row.synced_at = "ready", None, _now()
    row.remote_modified_at = modified_at or row.remote_modified_at
    await session.commit()
    return changed


async def store_problem(session: AsyncSession, source_id: uuid.UUID, message: str) -> bool:
    """A fetch failed: say why on the source, and keep whatever text it had."""
    row = await session.get(SourceRecord, source_id)
    if row is None:
        return False
    row.status, row.error, row.synced_at = "error", message[:500], _now()
    await session.commit()
    return False
