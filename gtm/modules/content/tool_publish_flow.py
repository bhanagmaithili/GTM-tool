"""Publish to a tool, the flow: what approval starts, what a person's click does, what a tool's answer does to a piece, and the status check.

- `on_approved`: with the slot on, the piece becomes `ready` (a person clicks here) or the adapter makes a draft in the tool and it becomes `staged`. A problem is kept on the row as `failed`
  (it can be tried again) and never stops the approval.
- `act`: a person's button (Post, Send test, Try again). The tool is asked once per attempt key.
- `apply`: one Outcome onto the row; `live` runs Mark as posted (with the address when the tool gives one), so the Measure task follows.
- `check_one` / `check_all`: read-only; the hourly job and Refresh status. While every slot is OFF the job does nothing.
Tests hand in a fake client; without one the adapter's own `connect` is used.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import tool_publish as rules
from gtm.modules.content.models import ContentPieceEventRecord as Event
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content.tool_publish import Adapter, Call, NotConnected, Outcome, ToolSaysNo
from gtm.modules.content.tool_publish_models import PublishSlotRecord as Slot
from gtm.modules.content.tool_publish_models import ToolPublishRecord as Row
from gtm.modules.content.tool_publish_registry import ADAPTERS, for_kind, for_piece
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, Problem
from gtm.platform.types import utc_now_naive

logger = logging.getLogger(__name__)
CHECK_BATCH = 100
UNEXPECTED = "The tool step stopped with an error. Ask an admin to check Settings > Integrations."


async def row_of(session: AsyncSession, piece_id: uuid.UUID) -> Row | None:
    return await session.scalar(select(Row).where(Row.piece_id == piece_id))


async def adapter_on(session: AsyncSession, piece: Piece | str) -> tuple[Adapter, Slot] | None:
    """The adapter for this piece (its kind and its plan channel), only while its slot is on. A bare kind (no piece at hand) takes the first adapter for the kind."""
    adapter = for_kind(piece) if isinstance(piece, str) else for_piece(piece)
    slot = await session.get(Slot, adapter.slot) if adapter else None
    if not (adapter and slot is not None and rules.slot_on(slot)):
        return None
    if adapter.connected is not None and not await adapter.connected(session):
        return None  # switched on but the tool is not connected: by hand, exactly as with the slot off (a person can still post it and say where)
    return adapter, slot


async def by_tool_only(session: AsyncSession, piece: Piece) -> bool:
    """True while the tool reports on this piece (its slot is on and it is ready or staged): then there is no Mark as posted by hand."""
    row = await row_of(session, piece.id)
    found = await adapter_on(session, piece)
    if found is not None and found[0].no_hand_posting and piece.status == "approved":
        return True  # a website page through its tool: Posted comes only from the tool's check, in any state of its row
    return row is not None and row.state in rules.OPEN_STATES and found is not None


async def _call(session: AsyncSession, adapter: Adapter, slot: Slot, piece: Piece, now: datetime, client: Any, actor: Actor | None = None, *, connect: bool = True) -> Call:
    settings = dict(slot.settings or {})
    if adapter.delivery is not None:
        settings = await adapter.delivery(session, piece, settings)
    if client is None and connect:
        client = await adapter.connect(session, piece, settings, now)
    return Call(session=session, now=now, settings=settings, client=client, actor=actor)


async def apply(session: AsyncSession, piece: Piece, row: Row, outcome: Outcome | None, now: datetime, by_id: uuid.UUID | None = None) -> bool:
    """Put one Outcome on the row. Returns True when anything changed. Going live marks the piece posted. Does not commit."""
    if outcome is None:
        return False
    changed = False
    if outcome.external_id and outcome.external_id != row.external_id:
        row.external_id, changed = outcome.external_id[:200], True
    if outcome.url and outcome.url != row.url:
        row.url, changed = outcome.url, True
    if outcome.details and any(row.details.get(k) != v for k, v in outcome.details.items()):
        row.details, changed = {**(row.details or {}), **outcome.details}, True
    moving = bool(outcome.state) and outcome.state != row.state
    note = (outcome.note or None) if outcome.note is not None or not moving else None  # a move with no words clears the old note; an empty note ("") clears it without a move
    if (outcome.note is not None or moving) and note != row.note:
        row.note, changed = note, True
    if outcome.state and outcome.state != row.state:
        rules.move(row, outcome.state)
        changed = True
        if outcome.state == "live":
            row.live_at = outcome.at or now
            await _mark_posted(session, piece, row, by_id, now)
    if changed:
        row.updated_at = now
        if moving:  # a details-only change (a reply count, a check time) does not make the piece look freshly edited
            piece.updated_at = now
    return changed


async def _mark_posted(session: AsyncSession, piece: Piece, row: Row, by_id: uuid.UUID | None, now: datetime) -> None:
    """The same end as Mark as posted. With a public address it lands on the piece's marketing asset; an email or a mail draft has none, so the piece is marked posted with what was sent in its history."""
    if piece.status != "approved":
        return
    if row.url:
        from gtm.modules.content import tool_publish_posted

        adapter = ADAPTERS[row.slot]
        try:
            async with session.begin_nested():
                if adapter.before_live:
                    await adapter.before_live(session, piece, row.url)
                await tool_publish_posted.with_address(session, piece, row.url, by_id, now)
            if adapter.after_live:
                await adapter.after_live(session, piece)
            return
        except Problem as error:  # e.g. another asset already has that address: the piece is still posted, the address stays on the row
            logger.warning("Piece %s went live but its address was not kept on an asset: %s", piece.id, error)
    if piece.status == "approved":
        piece.status, piece.posted_at, piece.owner_id = "posted", row.live_at or now, None
        from gtm.modules.content import bell

        await bell.clear_make_live(session, piece)
        session.add(Event(piece_id=piece.id, kind="posted", by_id=by_id, body=row.note or ADAPTERS[row.slot].words.get("live", "Sent"), created_at=now))


async def _run(session: AsyncSession, piece: Piece, row: Row, step, call: Call, by_id: uuid.UUID | None = None, *, fails_row: bool = True) -> bool:
    """One tool call. A refusal by the tool is kept on the row as failed with its plain words; nothing raises except 'not connected'."""
    try:
        return await apply(session, piece, row, await step(call, piece, row), call.now, by_id)
    except ToolSaysNo as error:
        outcome = Outcome(state="failed" if fails_row else None, note=str(error)[:500])
    except (NotConnected, Conflict, Forbidden):
        raise
    except Exception:  # noqa: BLE001 - kept on the piece in plain words and handed to a person
        logger.exception("Tool step for piece %s failed", piece.id)
        outcome = Outcome(state="failed", note=UNEXPECTED)
    return await apply(session, piece, row, outcome, call.now, by_id)


async def on_approved(session: AsyncSession, piece: Piece, now: datetime | None = None, client: Any = None) -> Row | None:
    """Called when a piece gets its final approval. With no adapter for its kind, or the slot off, nothing happens (the person posts by hand as before). Never raises."""
    found = await adapter_on(session, piece)
    if found is None or piece.status != "approved":
        return None
    adapter, slot = found
    now = now or utc_now_naive()
    row = await row_of(session, piece.id)
    if row is None:
        row = Row(id=uuid.uuid4(), piece_id=piece.id, slot=adapter.slot, state="none", details={}, created_at=now, updated_at=now)
        session.add(row)
    elif row.state not in ("none", "failed"):
        return row
    row.slot, row.key, row.note = adapter.slot, rules.new_key(), None
    await session.flush()
    if adapter.start is None:
        rules.move(row, adapter.first_state)
        return row
    try:
        async with session.begin_nested():
            await _run(session, piece, row, adapter.start, await _call(session, adapter, slot, piece, now, client))
    except Problem as error:  # not connected, or the piece lacks something the tool needs
        rules.move(row, "failed")
        row.note = rules.words_of(error)
    except Exception:  # noqa: BLE001 - an approval is never stopped by a tool
        logger.exception("Starting the tool step for piece %s failed", piece.id)
        rules.move(row, "failed")
        row.note = UNEXPECTED
    return row


async def act(session: AsyncSession, actor: Actor, piece: Piece, name: str, client: Any = None, now: datetime | None = None) -> Row:
    """A person's button. 'retry' starts a failed piece again; anything else is one of the adapter's actions."""
    found = await adapter_on(session, piece)
    row = await row_of(session, piece.id)
    if found is None:
        raise NotConnected("This publish slot is switched off.")
    adapter, slot = found
    now = now or utc_now_naive()
    if name == "create":
        if piece.status != "approved" or (row is not None and row.state != "none") or not (actor.is_admin or actor.user_id == piece.author_id):
            raise Conflict("There is nothing to create for this piece.")  # also a second press: the first already made the row
        return await on_approved(session, piece, now, client) or row
    if name == "retry":
        if row is None or row.state != "failed" or not (actor.is_admin or actor.user_id == piece.author_id):
            raise Conflict("There is nothing to try again for this piece.")
        return await on_approved(session, piece, now, client) or row
    action = adapter.action(name)
    if row is None or action is None:
        raise Conflict("That can't be done for this piece.")
    if not rules.may_act(actor, piece, row, action, dict(slot.settings or {})):
        raise Forbidden("Only its author can do that, and only while it is waiting." if action.who == "author_only" else "Only its author or an admin can do that, and only while it is waiting.")
    row.acted_by_id, row.acted_at = actor.user_id, now
    await _run(session, piece, row, action.run, await _call(session, adapter, slot, piece, now, client, actor), actor.user_id, fails_row=action.fails_row)
    return row


async def check_one(session: AsyncSession, piece: Piece, row: Row, client: Any = None, now: datetime | None = None) -> bool:
    """Ask the tool about one piece (read-only toward the tool) and apply the answer. A tool that cannot be reached is a note, never a failure; only an adapter finding its draft gone sets failed."""
    found = await adapter_on(session, piece)
    if found is None:
        raise NotConnected("This publish slot is switched off.")
    if row.state not in rules.CHECKED_STATES:
        return False
    adapter, slot = found
    now = now or utc_now_naive()
    call = await _call(session, adapter, slot, piece, now, client)
    row.checked_at = now
    try:
        return await apply(session, piece, row, await adapter.check(call, piece, row), now)
    except ToolSaysNo as error:
        return await apply(session, piece, row, Outcome(note=str(error)[:500], details={"check_failed_at": now.isoformat()}), now)


async def check_all(session: AsyncSession, clients: dict[str, Any] | None = None, *, strict: bool = False) -> dict[str, int]:
    """The hourly check and the list's Refresh status: every staged or live-and-watched piece of every slot that is on, oldest check first. One piece failing never stops the others. The caller commits."""
    on = [s.key for s in (await session.scalars(select(Slot).where(Slot.enabled.is_(True)))).all() if s.key in ADAPTERS]
    if not on:
        if strict:
            raise NotConnected("No publish slot is switched on.")
        return {"checked": 0, "changed": 0}
    watched = and_(Row.state == "live", Row.details["watch_until"].astext > utc_now_naive().isoformat())  # a live piece an adapter still watches (replies), until the time it set
    rows = (await session.scalars(select(Row).where(Row.slot.in_(on), or_(Row.state == "staged", watched)).order_by(Row.checked_at.asc().nulls_first(), Row.id).limit(CHECK_BATCH))).all()
    checked = changed = 0
    for row in rows:
        piece = await session.get(Piece, row.piece_id)
        if piece is None:
            continue
        try:
            async with session.begin_nested():
                changed += int(await check_one(session, piece, row, (clients or {}).get(row.slot)))
            checked += 1
        except NotConnected:
            continue  # that tool is not connected; the others still get checked
        except Exception:  # noqa: BLE001 - one piece never stops the others
            logger.exception("Tool status check of piece %s failed", piece.id)
    return {"checked": checked, "changed": changed}


async def set_details(session: AsyncSession, actor: Actor, piece: Piece, given: dict[str, str | None], now: datetime | None = None) -> Row:
    """What the author fills in for the tool before it goes out. Its author or an admin, until the piece is with the tool (or after a failure)."""
    adapter = for_piece(piece)
    if adapter is None or not adapter.detail_names:
        raise Conflict("This kind of piece has nothing to fill in for a tool.")
    if unknown := sorted(set(given) - set(adapter.detail_names)):
        raise Conflict(f"Not something this tool takes: {', '.join(unknown)}.")
    if not (actor.is_admin or actor.user_id == piece.author_id):
        raise Forbidden("Only its author or an admin can change these.")
    now = now or utc_now_naive()
    row = await row_of(session, piece.id)
    if row is None:
        row = Row(id=uuid.uuid4(), piece_id=piece.id, slot=adapter.slot, state="none", details={}, created_at=now, updated_at=now)
        session.add(row)
    if row.state not in adapter.edit_when or piece.status == "posted":
        raise Conflict("These can't change once the piece is with its tool.")
    kept = dict(row.details or {})
    for name, value in given.items():
        if (value or "").strip():
            kept[name] = value.strip()[:500]
        else:
            kept.pop(name, None)
    row.details, row.updated_at = kept, now
    await session.flush()
    return row
