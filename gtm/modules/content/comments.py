"""Piece comments (P1): a comment may quote the draft, can be resolved, and tells the author on the bell. Stored in the existing history (content_piece_events): no table.

A plain comment's body is its text, as before. A comment with a quote (or an approval note, which is born resolved) keeps its body as a small JSON object so the text, quote, prefix and suffix travel in the one column; ``decode`` is the one reader. A ``comment_resolved`` line has the comment's id as its body.
"""
from __future__ import annotations

import json
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import bell
from gtm.modules.content.comment_schemas import CommentIn
from gtm.modules.content.models import ContentPieceEventRecord as Event
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.platform.auth import Actor
from gtm.platform.errors import NotFound
from gtm.platform.types import utc_now_naive

RESOLVED = "comment_resolved"


def encode(text: str, quote: str | None = None, prefix: str | None = None, suffix: str | None = None, closed: bool = False) -> str:
    """A person's comment, as the comment endpoint stores it: ALWAYS a small JSON wrapper. Only these are comments; a plain body in a 'comment' history line is the system's own note (agent failure, 'Written by hand', skipped steps) and is never open."""
    return json.dumps({"text": text, "quote": (quote or "").strip() or None, "prefix": prefix or None, "suffix": suffix or None, "closed": closed, "c": 1}, ensure_ascii=False)


def is_comment(body: str | None) -> bool:
    return bool(body) and body.startswith('{"text"') and '"c": 1' in body


def decode(body: str | None) -> dict:
    """{text, quote, prefix, suffix, closed} of a history line's stored body. A plain body (no wrapper) is a system line: closed, no quote."""
    plain = {"text": body, "quote": None, "prefix": None, "suffix": None, "closed": True}
    if not is_comment(body):
        return plain
    try:
        found = json.loads(body)
    except ValueError:
        return plain
    return {**plain, "closed": False, **{k: found[k] for k in plain if k in found}} if isinstance(found, dict) and "text" in found else plain


async def _events(session: AsyncSession, piece_id: uuid.UUID) -> list[Event]:
    return list((await session.scalars(select(Event).where(Event.piece_id == piece_id, Event.kind.in_(("comment", RESOLVED))).order_by(Event.created_at, Event.id))).all())


def _resolved_ids(rows: list[Event]) -> set[str]:
    return {(e.body or "").strip() for e in rows if e.kind == RESOLVED}


def open_in(rows: list[Event]) -> int:
    """People's comments not yet resolved. The agent's own draft note and approval notes are not comments to answer."""
    done = _resolved_ids(rows)
    return len([e for e in rows if e.kind == "comment" and e.by_id is not None and str(e.id) not in done and not decode(e.body)["closed"]])


async def open_count(session: AsyncSession, piece_id: uuid.UUID) -> int:
    return open_in(await _events(session, piece_id))


def decorate(rows: list[Event], events: list) -> None:
    """Fill the comment fields on the history lines the read returns (``events`` is in the same order as ``rows``)."""
    done = _resolved_ids(rows)
    for row, out in zip(rows, events, strict=True):
        if row.kind == RESOLVED:
            try:
                out.comment_id = uuid.UUID((row.body or "").strip())
            except ValueError:
                out.comment_id = None
        elif row.kind == "comment":
            found = decode(row.body)
            out.body, out.quote, out.prefix, out.suffix = found["text"], found["quote"], found["prefix"], found["suffix"]
            out.resolved = (str(row.id) in done or bool(found["closed"])) if is_comment(row.body) else None  # None: a system line, not a comment


async def with_author(session: AsyncSession, pieces: list[Piece]) -> set[uuid.UUID]:
    """THE 'waiting on me' rule for a piece in review: it is waiting on its AUTHOR once someone else has commented since it was last sent for review (resolving a comment does not hand it back). Only the author pressing Send for review again does: that writes a new 'submitted' line in the history, and only comments after the latest one count (no stored flag, no migration). The status stays in_review. My day, the Pieces views and the piece read all ask here."""
    wanted = {p.id: p for p in pieces if p.status == "in_review"}
    if not wanted:
        return set()
    rows = list((await session.scalars(select(Event).where(Event.piece_id.in_(wanted), Event.kind.in_(("comment", RESOLVED, "submitted"))).order_by(Event.created_at, Event.id))).all())
    since, found = {}, set()
    for e in rows:
        if e.kind == "submitted":
            since[e.piece_id] = e.created_at
    for e in rows:
        if e.kind == "comment" and e.by_id is not None and e.by_id != wanted[e.piece_id].author_id and not decode(e.body)["closed"] and e.created_at >= since.get(e.piece_id, e.created_at):
            found.add(e.piece_id)
    return found


async def author_may_edit(session: AsyncSession, actor: Actor, piece: Piece) -> bool:
    """While a piece in review waits on its author, the AUTHOR (nobody else) may edit it and send it for review again."""
    return piece.status == "in_review" and actor.user_id == piece.author_id and piece.id in await with_author(session, [piece])


async def resend(session: AsyncSession, actor: Actor, piece: Piece) -> None:
    """The author sends a piece in review for review again with comments still open: it goes back to the reviewer (a new 'submitted' line); open comments never block it."""
    now = utc_now_naive()
    session.add(Event(piece_id=piece.id, kind="submitted", by_id=actor.user_id, body=None, created_at=now))
    piece.updated_at = now
    await bell.notify_to_review(session, piece)


async def add(session: AsyncSession, piece: Piece, actor: Actor, body: CommentIn) -> None:
    """Keep the comment, and tell the piece's author on the bell (not when the author wrote it themselves)."""
    now = utc_now_naive()
    row = Event(id=uuid.uuid4(), piece_id=piece.id, kind="comment", by_id=actor.user_id, body=encode(body.body.strip(), body.quote, body.prefix, body.suffix), created_at=now)
    session.add(row)
    piece.updated_at = now
    if piece.author_id and piece.author_id != actor.user_id:
        await bell.notify_comment(session, piece, row.id)


async def resolve(session: AsyncSession, piece: Piece, actor: Actor, comment_id: uuid.UUID) -> None:
    """Mark one comment of this piece resolved; resolving it twice changes nothing."""
    rows = await _events(session, piece.id)
    if not any(e.id == comment_id and e.kind == "comment" for e in rows):
        raise NotFound("That comment isn't on this piece.")
    if str(comment_id) in _resolved_ids(rows):
        return
    now = utc_now_naive()
    session.add(Event(piece_id=piece.id, kind=RESOLVED, by_id=actor.user_id, body=str(comment_id), created_at=now))
    piece.updated_at = now
