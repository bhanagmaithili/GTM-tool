"""The backlog's rules: who may decide on a channel, the status machine, the duplicate guard, the counters. Nothing here sends, posts or starts a Studio run."""
from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.marketing_backlog.models import BacklogEventRecord as Event
from gtm.modules.marketing_backlog.models import BacklogItemRecord as Item
from gtm.modules.marketing_backlog.schemas import BacklogChannel, BacklogEvent, BacklogItem, BacklogItemDetail, Counters, BacklogEvidence
from gtm.modules.marketing_plan import program_match
from gtm.modules.marketing_plan import roles as plan_roles
from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef

EDITABLE = ("suggested", "accepted")
FIELDS = ("title", "why_now", "evidence", "target_phrase", "audience", "angle", "suggested_format", "fact_ids")
LOW_WATER = 2  # X-9 (cadence) decides what "running low" means for a channel; until then fewer than this many Accepted items


def require_marketing(actor: Actor) -> None:
    """Every endpoint starts here: the Marketing team (and admins), never Sales or Partnerships."""
    if not actor.can("marketing_workspace"):
        raise Forbidden("The backlog is for the Marketing team.")


def normalise(title: str | None) -> str:
    """The title as the duplicate guard reads it: lower-case words only, so 'Pillar page: What is X?' and 'pillar page what is x' are one idea."""
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]+", " ", (title or "").lower())).strip()[:300]


async def channel_of(session: AsyncSession, channel_id: uuid.UUID) -> ChannelRecord:
    channel = await session.get(ChannelRecord, channel_id)
    if channel is None:
        raise NotFound("That channel isn't in the Marketing plan.")
    return channel


async def can_manage(session: AsyncSession, actor: Actor, channel: ChannelRecord) -> bool:
    """The channel's owner (the person on its row, or whoever holds the role on it), a Marketing head, or an admin. No names are in code."""
    if actor.is_admin or actor.role == "marketing_head" or channel.owner_user_id == actor.user_id:
        return True
    return channel.owner_user_id is None and await plan_roles.resolve(session, channel.owner_role) == actor.user_id


async def require_manage(session: AsyncSession, actor: Actor, channel: ChannelRecord) -> None:
    if not await can_manage(session, actor, channel):
        raise Forbidden("Only the channel's owner, a Marketing head or an admin decides on this backlog.")


def log(session: AsyncSession, item: Item, by_id: uuid.UUID | None, kind: str, body: str | None = None, now: datetime | None = None) -> None:
    session.add(Event(item_id=item.id, kind=kind, by_id=by_id, body=body, created_at=now or item.updated_at))


async def duplicate_reason(session: AsyncSession, channel: ChannelRecord, *, key: str, fingerprint: str | None = None, exclude: uuid.UUID | None = None) -> str | None:
    """Why this idea is already covered, in words; None when it is new. Rejected ideas count (so a rejected idea is not suggested again), and so does a posted piece of the channel."""
    if fingerprint:
        query = select(Item).where(Item.channel_id == channel.id, Item.fingerprint == fingerprint)
        hit = await session.scalar(query.where(Item.id != exclude) if exclude else query)
        if hit is not None:
            return f"already in the backlog as \"{hit.title}\" ({hit.status})"
    query = select(Item).where(Item.channel_id == channel.id, Item.dedupe_key == key)
    hit = await session.scalar(query.where(Item.id != exclude) if exclude else query)
    if hit is not None:
        return f"already in the backlog as \"{hit.title}\" ({hit.status})"
    wanted = program_match.channel_key(channel.name, loose=True)  # a piece keeps its sequence's channel text ('Pillar pages (5)'), the plan channel may have been renamed since
    posted = [t for t, c in (await session.execute(select(Piece.title, Piece.channel).where(Piece.status == "posted", Piece.channel.is_not(None)).order_by(Piece.posted_at.desc().nullslast()).limit(1500))).all() if program_match.channel_key(c, loose=True) == wanted]
    if any(normalise(t) == key for t in posted):
        return "a piece with this title is already posted on this channel"
    return None


async def refresh_todo(session: AsyncSession, channel_id: uuid.UUID, now: datetime) -> None:
    """Keep the channel's My day items (the grouped to-do; off by default) in step with a change. Imported here: todo imports approval, which imports this module."""
    from gtm.modules.marketing_backlog import todo

    await todo.safe_refresh(session, channel_id, now)


async def add_person(session: AsyncSession, actor: Actor, channel: ChannelRecord, kind: str, fields: dict[str, Any], now: datetime) -> Item:
    """A person adds an idea: the owner's own decision, so it starts Accepted."""
    await require_manage(session, actor, channel)
    key = normalise(fields["title"])
    if not key:
        raise Unprocessable("Give the idea a title.")
    if (why := await duplicate_reason(session, channel, key=key)) is not None:
        raise Conflict(f"That idea is {why}.")
    item = Item(id=uuid.uuid4(), channel_id=channel.id, kind=kind, source="person", added_by_id=actor.user_id, status="accepted", accepted_by_id=actor.user_id, accepted_at=now, dedupe_key=key,
                created_at=now, updated_at=now, **_clean(fields))  # fmt: skip
    session.add(item)
    await session.flush()
    log(session, item, actor.user_id, "created", "Added by a person; accepted as the owner's own decision.", now)
    await refresh_todo(session, channel.id, now)
    return item


def _clean(fields: dict[str, Any]) -> dict[str, Any]:
    out = {k: fields[k] for k in FIELDS if k in fields}
    if "evidence" in out:
        out["evidence"] = [e if isinstance(e, dict) else e.model_dump(exclude_none=True) for e in out["evidence"] or []]
    if "fact_ids" in out:
        out["fact_ids"] = [str(i) for i in out["fact_ids"] or []]
    return out


async def get(session: AsyncSession, item_id: uuid.UUID, *, for_update: bool = False) -> Item:
    """The idea; ``for_update`` locks its row, so a change and a run taking it as its theme cannot cross."""
    item = await session.get(Item, item_id, with_for_update=for_update)
    if item is None:
        raise NotFound("That backlog item doesn't exist.")
    return item


async def change(session: AsyncSession, actor: Actor, item: Item, fields: dict[str, Any], now: datetime) -> list[str]:
    """Edit an idea that has not been taken yet. Returns what changed, in words."""
    await require_manage(session, actor, await channel_of(session, item.channel_id))
    if item.status not in EDITABLE:
        raise Conflict("Only a Suggested or Accepted idea can be edited.")
    if item.awaiting_approval:
        raise Conflict("This idea is waiting for the approval step; it can't be edited until it has been decided.")
    channel = await channel_of(session, item.channel_id)
    new, changed = _clean(fields), []  # the caller passes only the fields the person actually sent
    if "title" in new:
        key = normalise(new["title"])
        if (why := await duplicate_reason(session, channel, key=key, exclude=item.id)) is not None:
            raise Conflict(f"That title is {why}.")
        item.dedupe_key = key
    for name, value in new.items():
        if getattr(item, name) != value:
            changed.append(name.replace("_", " "))
            setattr(item, name, value)
    if changed:
        item.updated_at = now
        log(session, item, actor.user_id, "edited", "Changed: " + ", ".join(changed), now)
    return changed


async def accept(session: AsyncSession, actor: Actor, item: Item, now: datetime) -> Item:
    await require_manage(session, actor, await channel_of(session, item.channel_id))
    if item.status != "suggested":
        raise Conflict("Only a Suggested idea can be accepted.")
    if item.awaiting_approval:
        raise Conflict("This idea is waiting for the approval step.")
    item.status, item.accepted_by_id, item.accepted_at, item.updated_at = "accepted", actor.user_id, now, now
    log(session, item, actor.user_id, "accepted", None, now)
    await refresh_todo(session, item.channel_id, now)
    return item


async def reject(session: AsyncSession, actor: Actor, item: Item, reason: str, now: datetime) -> Item:
    await require_manage(session, actor, await channel_of(session, item.channel_id))
    if item.status not in EDITABLE:
        raise Conflict("Only a Suggested or Accepted idea can be rejected.")
    was_waiting = bool(item.awaiting_approval)
    item.status, item.reject_reason, item.awaiting_approval, item.updated_at = "rejected", reason.strip(), False, now
    log(session, item, actor.user_id, "rejected", reason.strip(), now)
    if was_waiting:
        from gtm.modules.marketing_backlog import approval  # the approver's open task for it is closed with it (imported here: approval imports this module)

        await approval._close_task(session, item, now)
    await refresh_todo(session, item.channel_id, now)
    return item


async def reopen(session: AsyncSession, actor: Actor, item: Item, now: datetime) -> Item:
    """The owner undoes a rejection: the idea is Suggested again (unless something else now covers it)."""
    channel = await channel_of(session, item.channel_id)
    await require_manage(session, actor, channel)
    if item.status != "rejected":
        raise Conflict("Only a rejected idea can be reopened.")
    if (why := await duplicate_reason(session, channel, key=item.dedupe_key, exclude=item.id)) is not None:
        raise Conflict(f"That idea is {why}.")
    item.status, item.reject_reason, item.updated_at = "suggested", None, now
    log(session, item, actor.user_id, "reopened", None, now)
    await refresh_todo(session, item.channel_id, now)
    return item


async def counters(session: AsyncSession, channel_id: uuid.UUID) -> Counters:
    by_status = dict((await session.execute(select(Item.status, func.count()).where(Item.channel_id == channel_id).group_by(Item.status))).all())
    ever = (await session.scalar(select(func.count()).where(Item.channel_id == channel_id, Item.accepted_at.is_not(None), Item.source == "agent"))) or 0
    rejected = by_status.get("rejected", 0)
    decided = ever + await _rejected_suggestions(session, channel_id)
    return Counters(suggested=by_status.get("suggested", 0), accepted=by_status.get("accepted", 0), scheduled=by_status.get("scheduled", 0), done=by_status.get("done", 0), rejected=rejected,
                    ever_accepted=ever, ever_rejected=await _rejected_suggestions(session, channel_id), accept_rate=round(ever / decided, 3) if decided else None)  # fmt: skip


async def _rejected_suggestions(session: AsyncSession, channel_id: uuid.UUID) -> int:
    return (await session.scalar(select(func.count()).where(Item.channel_id == channel_id, Item.status == "rejected", Item.source == "agent"))) or 0


async def count_ready(session: AsyncSession, channel_id: uuid.UUID) -> int:
    """How many Accepted items wait for a run: the number X-9's 'Backlog running low' task reads."""
    return (await session.scalar(select(func.count()).where(Item.channel_id == channel_id, Item.status == "accepted"))) or 0


async def running_low(session: AsyncSession, channel_id: uuid.UUID, *, low: int = LOW_WATER) -> bool:
    return await count_ready(session, channel_id) < low


async def _people(session: AsyncSession, ids: set[uuid.UUID | None]) -> dict[uuid.UUID, PersonRef]:
    wanted = {i for i in ids if i}
    rows = (await session.scalars(select(UserRecord).where(UserRecord.id.in_(wanted)))).all() if wanted else []
    return {u.id: PersonRef(id=u.id, name=u.name) for u in rows}


async def items(session: AsyncSession, actor: Actor, rows: list[Item]) -> list[BacklogItem]:
    people = await _people(session, {i.added_by_id for i in rows} | {i.accepted_by_id for i in rows})
    channels = {c.id: c for c in (await session.scalars(select(ChannelRecord).where(ChannelRecord.id.in_({i.channel_id for i in rows})))).all()} if rows else {}
    allowed = {cid: await can_manage(session, actor, c) for cid, c in channels.items()}
    out = []
    for i in rows:
        who = people.get(i.added_by_id) if i.added_by_id else None
        out.append(BacklogItem(
            id=i.id, channel_id=i.channel_id, channel_name=channels[i.channel_id].name, kind=i.kind, title=i.title, why_now=i.why_now, evidence=[BacklogEvidence(**e) for e in i.evidence or []],
            target_phrase=i.target_phrase, audience=i.audience, angle=i.angle, suggested_format=i.suggested_format, priority=i.priority, fact_ids=[uuid.UUID(str(f)) for f in i.fact_ids or []],
            status=i.status, source=i.source, source_label="Agent suggestion" if i.source == "agent" else f"Added by {who.name if who else 'a person'}", added_by=who, reject_reason=i.reject_reason,
            accepted_by=people.get(i.accepted_by_id) if i.accepted_by_id else None, accepted_at=i.accepted_at, awaiting_approval=bool(i.awaiting_approval), sequence_id=i.sequence_id, run_id=i.run_id,
            piece_id=i.piece_id, can_manage=allowed[i.channel_id], created_at=i.created_at, updated_at=i.updated_at))  # fmt: skip
    return out


async def detail(session: AsyncSession, actor: Actor, item: Item) -> BacklogItemDetail:
    base = (await items(session, actor, [item]))[0]
    events = (await session.scalars(select(Event).where(Event.item_id == item.id).order_by(Event.created_at, Event.id))).all()
    people = await _people(session, {e.by_id for e in events})
    return BacklogItemDetail(**base.model_dump(), events=[BacklogEvent(kind=e.kind, by=people.get(e.by_id) if e.by_id else None, body=e.body, created_at=e.created_at) for e in events])


async def channel_list(session: AsyncSession, actor: Actor) -> list[BacklogChannel]:
    rows = (await session.execute(select(ChannelRecord, MotionRecord).join(MotionRecord, MotionRecord.id == ChannelRecord.motion_id).order_by(MotionRecord.sort_order, ChannelRecord.sort_order, ChannelRecord.name))).all()
    people = await _people(session, {c.owner_user_id for c, _ in rows})
    return [BacklogChannel(id=c.id, name=c.name, motion_name=m.name, owner=people.get(c.owner_user_id) if c.owner_user_id else None, owner_note=c.owner_note, can_manage=await can_manage(session, actor, c),
                           counters=await counters(session, c.id)) for c, m in rows]  # fmt: skip
