"""Marketing's bell: four alerts for the Review & send and My day steps, written when the step starts and put away when it moves on.

``piece_to_review`` goes to the current step's approver, ``piece_sent_back`` to the author, ``piece_approved_make_live`` to whoever makes the piece live
(``queues.publisher_of``), ``theme_needed`` to the person a theme task is for. They are Marketing's own: the row carries workspace "marketing", and only an
active person who holds the Marketing workspace capability gets one, so a Sales or Partnerships user never does, even as the approver of a piece. A test piece
(``queues.is_test_title``) never notifies, except on a channel that is on the new flow (``mp_channel.new_flow``): there we test in production on purpose, so a TEST-titled piece rings the hand-over bell like any other (title shown). One row per (person, kind, piece or task): asking twice does not double up, and a step that starts again
(sent back, then sent for review again) reopens the same row, because (user, dedup_key) is unique in ``notifications``.

Clearing is eager where this module's hooks are (submit, send back, approve, mark as posted) and lazy elsewhere: ``sweep`` puts away a make-live alert once its piece is no
longer approved, and a theme alert once its task is no longer open (the tasks module has many close paths, so none is hooked); every producer call runs it.
"""
from __future__ import annotations

import logging
import uuid
from typing import Any

from sqlalchemy import DateTime, String, Text, cast, column, exists, func, select, table, update
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import queues
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.tasks.repo import tasks
from gtm.platform import workspace
from gtm.platform.identity import UserRecord, capabilities_for
from gtm.platform.types import utc_now_naive

log = logging.getLogger(__name__)
TO_REVIEW, SENT_BACK, MAKE_LIVE, THEME, COMMENT = "piece_to_review", "piece_sent_back", "piece_approved_make_live", "theme_needed", "piece_comment"
_bell = table(
    "notifications", column("id", UUID(as_uuid=True)), column("user_id", UUID(as_uuid=True)), column("type", String), column("title", String), column("body", Text),
    column("action_payload", JSONB), column("dedup_key", String), column("read_at", DateTime), column("dismissed_at", DateTime), column("created_at", DateTime),
    column("updated_at", DateTime), column("workspace", String),
)  # fmt: skip


async def _marketing_person(session: AsyncSession, user_id: uuid.UUID | None) -> bool:
    """Only an active person who works in the Marketing workspace hears these; Sales and Partnerships users never do."""
    person = await session.get(UserRecord, user_id) if user_id else None
    return person is not None and person.is_active and workspace.CAPABILITIES[workspace.MARKETING] in await capabilities_for(session, person.role, person.id)


async def _put(session: AsyncSession, user_id: uuid.UUID | None, kind: str, ref: uuid.UUID, title: str, body: str, payload: dict[str, Any]) -> bool:
    """Write (or reopen) the one alert for this person and thing. True when something new is on their bell."""
    if not await _marketing_person(session, user_id):
        log.info("bell %s for %s %s skipped: %s", kind, "piece/task", ref, "no one named" if user_id is None else f"{user_id} is not an active person with the Marketing workspace capability")  # a skipped bell says why
        return False
    now, key = utc_now_naive(), f"{kind}:{ref}:{user_id}"
    row = (await session.execute(select(_bell.c.id, _bell.c.dismissed_at).where(_bell.c.user_id == user_id, _bell.c.dedup_key == key).limit(1))).first()
    if row is not None and row.dismissed_at is None:
        return False  # already open: no duplicate
    values = {"title": title[:300], "body": body, "action_payload": payload, "dismissed_at": None, "read_at": None, "created_at": now, "updated_at": now}
    if row is None:
        await session.execute(_bell.insert().values(id=uuid.uuid4(), user_id=user_id, type=kind, dedup_key=key, workspace=workspace.MARKETING, **values))
    else:
        await session.execute(update(_bell).where(_bell.c.id == row.id).values(**values))
    return True


async def _clear(session: AsyncSession, kind: str, ref: uuid.UUID, *, keep_user: uuid.UUID | None = None) -> None:
    now = utc_now_naive()
    where = [_bell.c.type == kind, _bell.c.dedup_key.like(f"{kind}:{ref}:%"), _bell.c.dismissed_at.is_(None)]
    if keep_user is not None:
        where.append(_bell.c.user_id != keep_user)
    await session.execute(update(_bell).where(*where).values(dismissed_at=now, updated_at=now))


async def _silent(session: AsyncSession, piece: Piece) -> bool:
    """A test piece (by its title) tells nobody, unless its channel is on the new flow. Lazy import: ``piece_fields`` pulls in much of the content module."""
    if not queues.is_test_title(piece.title):
        return False
    from gtm.modules.content import piece_fields

    silent = piece_fields.record_of(await piece_fields.records(session), piece.channel) is None
    if silent:
        log.info("bell for test piece %s skipped: its channel %r is not on the new flow", piece.id, piece.channel)
    return silent


async def clear_make_live(session: AsyncSession, piece: Piece) -> None:
    """Marked as posted: the publisher's 'make it live' alert is put away at once (the sweep would only do it on the next producer call)."""
    await _clear(session, MAKE_LIVE, piece.id)


def _name(piece: Piece) -> str:
    return (piece.title or "").strip() or "A piece"


def changes_in(note: str | None) -> int:
    """How many changes a send-back note asks for: its non-empty lines, at least one."""
    return max(1, len([line for line in (note or "").splitlines() if line.strip()]))


async def notify_to_review(session: AsyncSession, piece: Piece) -> None:
    """The step starts: its approver is asked. An earlier approver's alert and any 'sent back' alert are put away."""
    await _clear(session, TO_REVIEW, piece.id, keep_user=piece.approver_id)
    await _clear(session, SENT_BACK, piece.id)
    if await _silent(session, piece):
        return
    await sweep(session)
    await _put(session, piece.approver_id, TO_REVIEW, piece.id, f"{_name(piece)} is waiting for your approval", "Open it in Review & send to approve it or send it back.", {"piece_id": str(piece.id)})


async def notify_sent_back(session: AsyncSession, piece: Piece, n_changes: int) -> None:
    """Sent back: the approver's alert is put away and the author is told."""
    await _clear(session, TO_REVIEW, piece.id)
    if await _silent(session, piece):
        return
    await sweep(session)
    plural = "change" if n_changes == 1 else "changes"
    await _put(session, piece.author_id, SENT_BACK, piece.id, f"Your {_name(piece)} was sent back ({n_changes} {plural})", "Open it in Review & send to see what to change.", {"piece_id": str(piece.id), "changes": n_changes})


async def notify_comment(session: AsyncSession, piece: Piece, comment_id: uuid.UUID) -> None:
    """Someone commented on the piece: its author is told, so a comment is not missed (one alert per comment)."""
    if await _silent(session, piece):
        return
    await _put(session, piece.author_id, COMMENT, comment_id, f"New comment on {_name(piece)}", "Open the piece to read it.", {"piece_id": str(piece.id), "comment_id": str(comment_id)})


async def notify_approved_make_live(session: AsyncSession, piece: Piece) -> None:
    """Approved: the approver's alert is put away and whoever makes it live is told."""
    await _clear(session, TO_REVIEW, piece.id)
    if await _silent(session, piece):
        return
    await sweep(session)
    await _put(session, await queues.publisher_of(session, piece), MAKE_LIVE, piece.id, f"{_name(piece)} is approved, make it live", "Open it in Review & send to make it live.", {"piece_id": str(piece.id)})


async def after_approve(session: AsyncSession, piece: Piece) -> None:
    """Whatever the approve call left: approved (make it live), the next step in review (its approver is asked), or back with the author for the next stage (nothing)."""
    if piece.status == "approved":
        await notify_approved_make_live(session, piece)
    elif piece.status == "in_review":
        await notify_to_review(session, piece)
    else:
        await _clear(session, TO_REVIEW, piece.id)


async def notify_theme_needed(session: AsyncSession, task: Any) -> None:
    """A run waits for its theme: the person the task is for is asked. ``task`` has ``id``, ``assigned_to_id`` and ``channel``."""
    await sweep(session)
    await _put(session, task.assigned_to_id, THEME, task.id, f"Choose the theme: {task.channel or 'this channel'}", "Open the task to pick the theme and start the draft.", {"task_id": str(task.id)})


def _ref() -> Any:
    return cast(func.split_part(_bell.c.dedup_key, ":", 2), UUID(as_uuid=True))


async def sweep(session: AsyncSession) -> None:
    """Put away what has moved on without a hook: a make-live alert whose piece is no longer approved, a theme alert whose task is no longer open."""
    now = utc_now_naive()
    for kind, still in ((MAKE_LIVE, exists().where(Piece.id == _ref(), Piece.status == "approved")), (THEME, exists().where(tasks.c.id == _ref(), tasks.c.status == "open"))):
        await session.execute(update(_bell).where(_bell.c.type == kind, _bell.c.dismissed_at.is_(None), ~still).values(dismissed_at=now, updated_at=now))
