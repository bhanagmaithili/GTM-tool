"""The redesigned Backlog page's extras: the channel list with its new fields, the order of Up next (accepted ideas, oldest ``accepted_at`` first, the same order the runner takes them in), Move up and Back to review.

No schema change: Move up swaps ``accepted_at`` with the idea above it, in one transaction with both rows locked, so ``theme.take_next`` and ``fill_waiting`` (which read ``accepted_at, id``) take the new top one. Nothing here sends, posts or starts a Studio run.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.modules.marketing_backlog import intel, run_context, service
from gtm.modules.marketing_backlog.models import BacklogItemRecord as Item
from gtm.modules.marketing_backlog.schemas import BacklogChannel, NextRun
from gtm.modules.marketing_plan import program_match
from gtm.modules.marketing_plan import roles as plan_roles
from gtm.modules.marketing_plan.models import ChannelRecord
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict

_PER = {"week": "per week", "fortnight": "per fortnight", "month": "per month"}


def _queue_filter(channel_id):  # noqa: ANN001, ANN202
    """Up next: Accepted and not waiting for the approval step (the same filter the runner uses)."""
    return (Item.channel_id == channel_id, Item.status == "accepted", Item.awaiting_approval.is_(False))


async def queue(session: AsyncSession, channel_id, *, for_update: bool = False) -> list[Item]:  # noqa: ANN001
    query = select(Item).where(*_queue_filter(channel_id)).order_by(Item.accepted_at, Item.id)
    return list((await session.scalars(query.with_for_update() if for_update else query)).all())


async def move_up(session: AsyncSession, actor: Actor, item: Item, now: datetime) -> Item:
    """Put an Up next idea one place higher. 409 when it is not in Up next or is already on top."""
    channel = await service.channel_of(session, item.channel_id)
    await service.require_manage(session, actor, channel)
    rows = await queue(session, item.channel_id, for_update=True)
    at = next((n for n, r in enumerate(rows) if r.id == item.id), None)
    if at is None:
        raise Conflict("Only an idea in Up next can be moved up.")
    if at == 0:
        raise Conflict("This idea is already on top of Up next.")
    above = rows[at - 1]
    mine, theirs = item.accepted_at, above.accepted_at
    item.accepted_at, above.accepted_at = theirs, mine
    if mine == theirs:  # a tie is ordered by id: break it so the swap changes the order
        item.accepted_at = theirs - timedelta(microseconds=1)
    item.updated_at = above.updated_at = now
    service.log(session, item, actor.user_id, "moved_up", f'Moved above "{above.title}".', now)
    return item


async def back_to_review(session: AsyncSession, actor: Actor, item: Item, now: datetime) -> Item:
    """An Accepted idea that no run has taken goes back to To review (Suggested)."""
    await service.require_manage(session, actor, await service.channel_of(session, item.channel_id))
    if item.status != "accepted":
        raise Conflict("Only an idea in Up next can go back to review.")
    item.status, item.accepted_by_id, item.accepted_at, item.awaiting_approval, item.updated_at = "suggested", None, None, False, now
    service.log(session, item, actor.user_id, "to_review", "Moved back to review.", now)
    await service.refresh_todo(session, item.channel_id, now)
    return item


def _cadence(c: ChannelRecord) -> str | None:
    if c.target_count and c.target_per:
        return "once" if c.target_per == "once" else f"{c.target_count} {_PER.get(c.target_per, c.target_per)}"
    return c.rhythm or None


async def _next_run(session: AsyncSession, c: ChannelRecord, top: Item | None) -> NextRun | None:
    wanted = program_match.channel_key(c.name, loose=True)  # the sequence may still say 'Pillar pages (5)' after the plan channel was renamed 'Pillar Pages'
    seq = next((s for s in (await session.scalars(select(Sequence).where(Sequence.status == "approved").order_by(Sequence.start_date, Sequence.id))).all() if program_match.channel_key(s.channel, loose=True) == wanted), None)
    if seq is None:  # no approved sequence: a new-flow channel's run has none, so ask the runs that have no sequence (run_context)
        found = await run_context.sequence_less_waiting(session, c.name)
        return NextRun(sequence_name=found[0].name, needs_theme_by=found[1].period_start, takes_item_id=top.id if top else None) if found else None
    waiting = await session.scalar(select(Run.period_start).where(Run.sequence_id == seq.id, (Run.theme.is_(None)) | (Run.theme == "")).order_by(Run.period_start).limit(1))
    return NextRun(sequence_name=seq.name, needs_theme_by=waiting, takes_item_id=top.id if top else None)


async def channel_list(session: AsyncSession, actor: Actor) -> list[BacklogChannel]:
    """service.channel_list plus the redesigned page's fields (all additive)."""
    out = await service.channel_list(session, actor)
    rows = {c.id: c for c in (await session.scalars(select(ChannelRecord).where(ChannelRecord.id.in_([c.id for c in out])))).all()} if out else {}
    for ch in out:
        c = rows[ch.id]
        top = (await queue(session, c.id))[:1]
        ch.parked = c.state == "parked"
        ch.cadence = _cadence(c)
        ch.next_run = await _next_run(session, c, top[0] if top else None)
        ch.to_review, ch.up_next = ch.counters.suggested, ch.counters.accepted
        ch.is_mine = c.owner_user_id == actor.user_id if c.owner_user_id else (c.owner_role is not None and await plan_roles.resolve(session, c.owner_role) == actor.user_id)
        ch.running = await intel._active_run(session, c.id) is not None  # noqa: SLF001
    return out


