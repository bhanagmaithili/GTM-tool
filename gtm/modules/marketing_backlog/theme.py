"""The backlog feeds the content sequences: when a run needs its theme, it takes the channel's NEXT Accepted idea (the oldest accepted first) and pre-fills the theme with it.

The idea becomes Scheduled with the sequence, run and piece it went into, and Done (Used) when its piece is approved or posted (checked in the daily runner, with the S3 Measure tasks). A person can
still overwrite the theme. With no Accepted idea, or when the sequence's channel is not one the Marketing plan names (or names twice), nothing changes: the theme step asks the person, as before.
Nothing here sends, posts or starts a Studio run.
"""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.modules.marketing_backlog import service
from gtm.modules.marketing_backlog.models import BacklogItemRecord as Item
from gtm.modules.marketing_plan import program_match
from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord


USED_STATUSES = ("approved", "posted")  # a piece in either state means its idea was used


async def channel_for(session: AsyncSession, channel: str | None, program: str | None) -> ChannelRecord | None:
    """The Marketing plan channel a sequence's channel name means; None when the name matches no channel, or more than one that its program cannot tell apart.
    Names compare with case, spacing and a trailing count or note such as '(5)' ignored on both sides; the program may be the motion's key, its label or 'A Be found' (program_match)."""
    wanted = program_match.channel_key(channel, loose=True)
    if not wanted:
        return None
    rows = [(c, m) for c, m in (await session.execute(select(ChannelRecord, MotionRecord).join(MotionRecord, MotionRecord.id == ChannelRecord.motion_id))).all() if program_match.channel_key(c.name, loose=True) == wanted]
    if len(rows) > 1 and program:
        canon = await program_match.canon(session)
        rows = [(c, m) for c, m in rows if canon(m.program_value or m.key) == canon(program)]
    return rows[0][0] if len(rows) == 1 else None


def notes_for(item: Item) -> str:
    """What the run's notes gain: why the idea, who it is for and its evidence, so the person (or the agent) writing the piece has them."""
    lines = [f"From the backlog: {item.title}"]
    for label, value in (("Why now", item.why_now), ("Target phrase", item.target_phrase), ("Audience", item.audience), ("Angle", item.angle), ("Suggested format", item.suggested_format)):
        if value:
            lines.append(f"{label}: {value}")
    lines += [f"Evidence: {e.get('excerpt') or e.get('ref')}" + (f" ({e['source']})" if e.get("source") else "") for e in item.evidence or [] if e.get("excerpt") or e.get("ref")]
    return "\n".join(lines)


async def take_next(session: AsyncSession, seq: Sequence, run: Run, now: datetime) -> Item | None:
    """Give the run its theme from the channel's next Accepted idea. Returns the idea, or None when there was nothing to take (the run is untouched)."""
    if (run.theme or "").strip():
        return None
    channel = await channel_for(session, seq.channel, seq.program)
    if channel is None:
        return None
    item = await session.scalar(
        select(Item).where(Item.channel_id == channel.id, Item.status == "accepted", Item.awaiting_approval.is_(False)).order_by(Item.accepted_at, Item.id).limit(1).with_for_update(skip_locked=True)
    )
    if item is None:
        return None
    run.theme = item.title
    run.notes = f"{run.notes}\n\n{notes_for(item)}" if (run.notes or "").strip() else notes_for(item)
    item.status, item.sequence_id, item.run_id, item.piece_id, item.updated_at = "scheduled", seq.id, run.id, run.piece_id, now
    service.log(session, item, None, "scheduled", f"Taken as the theme of {seq.name} ({run.period_start.isoformat()}).", now)
    await service.refresh_todo(session, channel.id, now)
    return item


async def scheduled_for(session: AsyncSession, run: Run) -> Item | None:
    """The idea a run was started from through X-9's seam (seam.mark_used), so the theme task can say where the theme came from."""
    return await session.scalar(select(Item).where(Item.run_id == run.id, Item.status == "scheduled").limit(1))


async def adopt(session: AsyncSession, seq: Sequence, run: Run, now: datetime) -> Item | None:
    """A theme a person typed (or pasted from an idea) that is the SAME words as an Accepted idea of the run's channel: that idea is the one used, so it is taken out of Up next for this run, the same as
    take_next. Without this the idea stayed Accepted ('Feeds the next run') while its page was already approved, and the next run would have used the same theme again. Nothing changes when the run
    already has an idea, the theme is empty, the channel is not one the plan names, or no Accepted idea has these words."""
    key = service.normalise(run.theme or "")
    if not key or await session.scalar(select(Item.id).where(Item.run_id == run.id, Item.status.in_(("scheduled", "done"))).limit(1)) is not None:
        return None
    channel = await channel_for(session, seq.channel, seq.program)
    if channel is None:
        return None
    item = await session.scalar(select(Item).where(Item.channel_id == channel.id, Item.status == "accepted", Item.awaiting_approval.is_(False), Item.dedupe_key == key).limit(1).with_for_update(skip_locked=True))
    if item is None:
        return None
    item.status, item.sequence_id, item.run_id, item.piece_id, item.updated_at = "scheduled", seq.id, run.id, run.piece_id, now
    service.log(session, item, None, "scheduled", f"Its words became the theme of {seq.name} ({run.period_start.isoformat()}).", now)
    await service.refresh_todo(session, channel.id, now)
    return item


async def link_piece(session: AsyncSession, run: Run, now: datetime) -> int:
    """The moment a run has a piece, the idea it took (Scheduled, run_id = this run) records that piece, instead of waiting for the daily sweep. Returns how many ideas were linked. (B3: take_next
    runs before the piece exists, so it stored None; only the daily sweep filled it in, and an idea read as not used.)"""
    ids = [i for i in [run.piece_id, *_ids(run.agent_piece_ids)] if i]
    if not ids:
        return 0
    linked = 0
    for item in (await session.scalars(select(Item).where(Item.run_id == run.id, Item.status == "scheduled", Item.piece_id.is_(None)))).all():
        item.piece_id, item.updated_at = ids[0], now
        service.log(session, item, None, "linked", "Its piece was made.", now)
        linked += 1
    return linked


async def release(session: AsyncSession, run_id: uuid.UUID, now: datetime) -> int:
    """A run that goes before anything was drafted gives its idea back: Scheduled becomes Accepted again. (No run can be cancelled yet; this is the seam for when one can.)"""
    freed = 0
    for item in (await session.scalars(select(Item).where(Item.run_id == run_id, Item.status == "scheduled"))).all():
        item.status, item.sequence_id, item.run_id, item.piece_id, item.updated_at = "accepted", None, None, None, now
        service.log(session, item, None, "released", "The run it was scheduled in did not go ahead.", now)
        freed += 1
    return freed


def _ids(raw: object) -> list[uuid.UUID]:
    """The piece ids a run lists, leaving out any value that is not an id (one bad value must not stop the daily sweep)."""
    out: list[uuid.UUID] = []
    for value in raw if isinstance(raw, list) else []:
        try:
            out.append(uuid.UUID(str(value)))
        except ValueError:
            continue
    return out


async def sync(session: AsyncSession, now: datetime) -> int:
    """For the daily runner: note the piece each Scheduled idea became, and mark it Done once that piece is approved or posted. Returns how many became Done; the caller commits.

    An idea is Done only if the run's theme is still the idea (the page lets a person change the theme): when it was changed, the idea goes back to Accepted instead, so it is not lost from the queue.
    Every Scheduled idea is looked at (they are few: one per run), the oldest first.
    """
    done = 0
    for item in (await session.scalars(select(Item).where(Item.status == "scheduled", Item.run_id.is_not(None)).order_by(Item.updated_at, Item.id))).all():
        run = await session.get(Run, item.run_id)
        if run is None:
            continue
        if service.normalise(run.theme or "") != item.dedupe_key:
            item.status, item.sequence_id, item.run_id, item.piece_id, item.updated_at = "accepted", None, None, None, now
            service.log(session, item, None, "released", "The theme of its run was changed, so the idea goes back to Accepted.", now)
            continue
        ids = [i for i in [run.piece_id, *_ids(run.agent_piece_ids)] if i]
        if ids and item.piece_id is None:
            item.piece_id = ids[0]
        used = await session.scalar(select(Piece.id).where(Piece.id.in_(ids), Piece.status.in_(USED_STATUSES)).limit(1)) if ids else None
        if used is not None:  # approved counts: the idea became a real piece the owner accepted (the Used & rejected tab), whether or not it is posted yet
            item.status, item.piece_id, item.updated_at = "done", used, now
            service.log(session, item, None, "done", "Its piece was approved or posted.", now)
            done += 1
    return done
