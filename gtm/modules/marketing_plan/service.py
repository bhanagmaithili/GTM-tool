"""Builds the PlanOverview and the motion pages from the plan rows and the Marketing tasks."""
from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import queues
from gtm.modules.myday.marketing_words import plain_title
from gtm.modules.marketing_plan import campaigns, chain_view, crm_readers, gates, grid_live, shared, standard, pointer, target, items as items_mod, roles, period as period_mod, tile_values, waiting as waiting_mod
from gtm.modules.marketing_plan.models import ChannelRecord, MotionRecord, TileRecord
from gtm.modules.marketing_plan.schemas import PlanChannelRow, PlanChoice, PlanCounts, PlanItemRow, PlanMotionHeader, PlanMotionPage, PlanOverview, PlanOwnerLoad, PlanTileRow
from gtm.modules.tasks.recurrence import LABELS as RECURRENCE_LABELS
from gtm.modules.marketing_plan.vocabulary import ITEM_STATUS_LABELS, STATE_LABELS, STATES, VERDICT_LABELS, WORKS_IN, WORKS_IN_STATUS, WORKS_IN_STATUS_LABELS, group_of
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive


async def _people(session: AsyncSession) -> dict[uuid.UUID, PersonRef]:
    rows = (await session.scalars(select(UserRecord))).all()
    return {u.id: PersonRef(id=u.id, name=u.name) for u in rows}


def _counts(items: list[items_mod.Item], start: datetime, end: datetime) -> PlanCounts:
    done, due, overdue = items_mod.counts(items, start, end)
    return PlanCounts(done=done, due=due, overdue=overdue)


def _tile(t: TileRecord) -> PlanTileRow:
    value = float(t.value) if t.value is not None else None
    target = float(t.target) if t.target is not None else None
    progress = min(1.0, value / target) if value is not None and target else None
    unbound = (t.source_kind == "manual" and t.value is None) or (t.source_kind in ("metric", "asset_metric") and not t.source_ref) or (t.source_kind == "crm_record" and not crm_readers.valid(t.source_ref)) or t.source_kind in ("tasks", "leads", "content", "events")
    return PlanTileRow(id=t.id, label=t.label, value=value, target=target, context=t.context, source=t.value_source, as_of=t.value_as_of, progress=progress, bound=not unbound)


def _headline(tiles: list[TileRecord]) -> str | None:
    first = tiles[0] if tiles else None
    return f"{first.label}: {float(first.value):g}" if first is not None and first.value is not None else None


def _header(m: MotionRecord, people, tiles: list[TileRecord], counts: PlanCounts) -> PlanMotionHeader:
    return PlanMotionHeader(
        id=m.id, key=m.key, letter=m.letter, name=m.name, purpose=m.purpose, goal=m.goal, leads=[people[uuid.UUID(i)] for i in m.lead_user_ids if uuid.UUID(i) in people], lead_note=m.lead_note,
        verdict=m.verdict, verdict_label=VERDICT_LABELS.get(m.verdict or ""), verdict_reason=m.verdict_reason, verdict_set_by=people.get(m.verdict_set_by_id) if m.verdict_set_by_id else None,
        verdict_set_at=m.verdict_set_at, verdict_due=m.verdict_set_at is None or utc_now_naive() - m.verdict_set_at > timedelta(days=7), counts=counts, headline=_headline(tiles),
    )


async def _point(session: AsyncSession, rows: list[PlanChannelRow]) -> None:
    """A channel that points at another motion reads it: its events, next event and checklist progress. The summary is read once per target."""
    targets = {r.points_to_motion for r in rows if r.points_to_motion}
    if not targets:
        return
    named = {m.key: m.name for m in (await session.scalars(select(MotionRecord).where(MotionRecord.key.in_(targets)))).all()}
    today = utc_now_naive().date()
    found = {k: await pointer.summary(session, k, named[k], today) for k in targets if k in named}
    for r in rows:
        r.pointer = found.get(r.points_to_motion or "")


async def _with_findings(session: AsyncSession, rows: list[PlanChannelRow]) -> None:
    """Open audit findings per channel (by the motion the audit belongs to and the channel the finding is filed under), shown on the channel's row."""
    from gtm.modules.marketing_plan.audit_models import AuditRecord, FindingRecord

    query = select(MotionRecord.key, func.coalesce(FindingRecord.channel, AuditRecord.channel), FindingRecord.severity, func.count()).select_from(FindingRecord).join(AuditRecord, AuditRecord.id == FindingRecord.audit_id).join(MotionRecord, MotionRecord.id == AuditRecord.motion_id, isouter=True).where(FindingRecord.status == "open").group_by(MotionRecord.key, func.coalesce(FindingRecord.channel, AuditRecord.channel), FindingRecord.severity)  # fmt: skip
    by: dict[tuple[str | None, str], list[int]] = {}
    for motion, channel, severity, n in (await session.execute(query)).all():
        if channel:
            both = by.setdefault((motion, channel), [0, 0])
            both[0] += n
            both[1] += n if severity == "high" else 0
    for r in rows:
        got = by.get((r.motion_key, r.name))
        if got:
            r.open_findings, r.high_findings = got


def tool_options(channels, tiles) -> list[PlanChoice]:
    """The tools a channel can name: every tool the CRM can connect to (by its proper name), the CRM's own places, and whatever channels already use, so a stored value is always on the list."""
    from gtm.modules.marketing_plan import gates

    names = [*dict.fromkeys(gates.DISPLAY.values()), "CRM", "CRM Sequences", "CRM Events", "Email", "Sheet"]
    names += [t for t in sorted({c.tool for c in channels if c.tool}) if t not in names]
    return [PlanChoice(value=n, label=n) for n in names]


def measured_options(channels, tiles) -> list[PlanChoice]:
    """What a channel can be measured by: the motion's tile labels, the families of synced numbers, and whatever channels already say."""
    from gtm.modules.marketing_plan import metric_map

    names = [t.label for t in tiles] + list(dict.fromkeys(r.family for r in metric_map.RULES))
    names += [c.measured_by for c in channels if c.measured_by]
    return [PlanChoice(value=n, label=n) for n in dict.fromkeys(names)]


def _no_channel(items: list[items_mod.Item], names: set[str]) -> int:
    """Open tasks whose channel is blank or is not one of these channel names (matched loosely): they belong to no channel row."""
    from gtm.modules.marketing_plan import program_match

    keys = {program_match.channel_key(n, loose=True) for n in names}
    return sum(1 for i in items if not i.completed and (not i.channel or program_match.channel_key(i.channel, loose=True) not in keys))


def _channel(c: ChannelRecord, m: MotionRecord, people, counts: PlanCounts) -> PlanChannelRow:
    status = WORKS_IN_STATUS.get(c.works_in or "")
    return PlanChannelRow(
        id=c.id, motion_key=m.key, motion_name=m.name, name=c.name, owner=people.get(c.owner_user_id) if c.owner_user_id else None, owner_note=c.owner_note, points_to_motion=c.points_to_motion, owner_role=c.owner_role, owner_role_label=roles.label(c.owner_role), approver_role=c.approver_role, approver_role_label=roles.label(c.approver_role), rhythm=c.rhythm, target_count=c.target_count, target_per=c.target_per, target_label=target.label(c.target_count, c.target_per),
        works_in=c.works_in, works_in_label=WORKS_IN.get(c.works_in or ""), works_in_status=status, works_in_status_label=WORKS_IN_STATUS_LABELS.get(status or ""),
        approver=people.get(c.approver_user_id) if c.approver_user_id else None, approver_note=c.approver_note, tool=c.tool, measured_by=c.measured_by, state=c.state,
        state_label=STATE_LABELS.get(c.state, c.state), state_reason=c.state_reason, group=group_of(c.state), result_so_far=c.result_so_far, result_source=c.result_source,
        result_as_of=c.result_as_of, counts=counts,
    )


def _item(i: items_mod.Item, motion: MotionRecord | None, people, parked: frozenset[str] = frozenset()) -> PlanItemRow:
    open_status = i.plan_status if i.plan_status in ITEM_STATUS_LABELS else "todo"
    status = "done" if i.completed else "needs_approval" if i.awaiting_approval else open_status
    labels = ITEM_STATUS_LABELS
    return PlanItemRow(
        id=i.id, title=plain_title(i.title), motion_key=motion.key if motion else None, motion_name=motion.name if motion else None, channel=i.channel, owner=people.get(i.owner_id) if i.owner_id else None,
        approver=people.get(i.approver_id) if i.approver_id else None, due_at=i.due_at, status=status, status_label=labels[status], overdue=i.overdue, done_when=i.done_when,
        conversion=i.item_type == "conversion_fix", item_type=i.item_type or "task", source=i.source or "person", source_ref=i.source_ref, published_link=i.published_link, campaign_ref=i.campaign_ref, owner_role=i.owner_role, owner_role_label=roles.label(i.owner_role), approver_role=i.approver_role, approver_role_label=roles.label(i.approver_role), account_id=uuid.UUID(i.account_id) if i.account_id else None,
        recurrence=i.recurrence, recurrence_label=RECURRENCE_LABELS.get(i.recurrence or ""),
        unassigned=not i.completed and ((i.owner_role is not None and i.owner_id is None) or (i.approver_role is not None and i.approver_id is None)), done_at=i.done_at, channel_parked=bool(i.channel) and i.channel in parked and not i.completed,
    )


async def _load(session: AsyncSession):
    motions = (await session.scalars(select(MotionRecord).order_by(MotionRecord.sort_order, MotionRecord.name))).all()
    channels = (await session.scalars(select(ChannelRecord).order_by(ChannelRecord.sort_order, ChannelRecord.name))).all()
    tiles = list((await session.scalars(select(TileRecord).order_by(TileRecord.sort_order))).all())
    await tile_values.apply(session, tiles)  # tiles that read metric values, asset metrics or ad exports
    return motions, channels, tiles


def _by_program(items: list[items_mod.Item], motions: list[MotionRecord]) -> dict[uuid.UUID, list[items_mod.Item]]:
    by_value = {m.program_value or m.key: m for m in motions}
    grouped: dict[uuid.UUID, list[items_mod.Item]] = defaultdict(list)
    for i in items:
        if i.program in by_value:
            grouped[by_value[i.program].id].append(i)
    return grouped


async def overview(session: AsyncSession, period: str) -> PlanOverview:
    now = utc_now_naive()
    start, end = period_mod.bounds(period, now.date())
    motions, channels, tiles = await _load(session)
    people = await _people(session)
    every = [i for i in await items_mod.read(session, now=now, unfiled=True) if not queues.is_test_title(i.title)]  # a test task is never listed or counted; includes tasks filed under no motion: the overdue list and load must see them
    grouped = _by_program(every, motions)
    by_id = {m.id: m for m in motions}
    tiles_of = defaultdict(list)
    for t in tiles:
        tiles_of[t.motion_id].append(t)
    headers = [_header(m, people, tiles_of[m.id], _counts(grouped[m.id], start, end)) for m in motions]
    rows = [_channel(c, by_id[c.motion_id], people, _counts([i for i in grouped[c.motion_id] if i.channel == c.name], start, end)) for c in channels]
    await _with_findings(session, rows)
    await _point(session, rows)
    await standard.attach(session, rows)
    await gates.attach(session, rows)
    await chain_view.attach(session, rows)
    await grid_live.attach(session, rows, people, start, end)
    shared.reset(session)  # the memo must not outlive the page read: it would keep the loaded rows alive and stale
    everything = [(i, by_id[mid]) for mid, group in grouped.items() for i in group]
    by_value = {m.program_value or m.key: m for m in motions}
    waiting = [_item(i, by_value.get(i.program or ""), people) for i in every if i.awaiting_approval and not queues.is_test_title(i.title)] + await waiting_mod.piece_rows(session, motions, people)  # My day's definition: tasks at needs_approval plus pieces in review, motion or not
    waiting.sort(key=lambda r: (r.due_at is None, r.due_at or now, r.title.lower()))
    late = [_item(i, by_value.get(i.program or ""), people) for i in every if i.overdue and not queues.is_test_title(i.title)]  # ALL open past due (same rule as My day), motion or not
    late.sort(key=lambda r: r.due_at or now)
    open_by_owner: dict[uuid.UUID, list[items_mod.Item]] = defaultdict(list)
    for i in every:
        if not i.completed and i.owner_id in people:
            open_by_owner[i.owner_id].append(i)
    load = sorted((PlanOwnerLoad(owner=people[o], open=len(v), overdue=sum(1 for i in v if i.overdue)) for o, v in open_by_owner.items()), key=lambda x: (-x.overdue, -x.open, x.owner.name))
    return PlanOverview(period_label=period_mod.label(period, start, end), motions=headers, needs_approval=waiting, overdue=late, channels=rows, load=load, plan_loaded=bool(motions), tasks_no_channel=_no_channel(every, {c.name for c in channels}))


async def motion_page(session: AsyncSession, key: str, period: str) -> PlanMotionPage | None:
    now = utc_now_naive()
    start, end = period_mod.bounds(period, now.date())
    motions, channels, tiles = await _load(session)
    motion = next((m for m in motions if m.key == key), None)
    if motion is None:
        return None
    people = await _people(session)
    mine = [i for i in _by_program(await items_mod.read(session, now=now), motions)[motion.id] if not queues.is_test_title(i.title)]  # a test task is never listed or counted
    my_tiles = [t for t in tiles if t.motion_id == motion.id]
    rows = [_channel(c, motion, people, _counts([i for i in mine if i.channel == c.name], start, end)) for c in channels if c.motion_id == motion.id]
    await _with_findings(session, rows)
    await _point(session, rows)
    await standard.attach(session, rows)
    await gates.attach(session, rows)
    await chain_view.attach(session, rows)
    await grid_live.attach(session, rows, people, start, end)
    shared.reset(session)  # the memo must not outlive the page read: it would keep the loaded rows alive and stale
    parked = frozenset(c.name for c in channels if c.motion_id == motion.id and group_of(c.state) == "parked")
    item_rows = sorted((_item(i, motion, people, parked) for i in mine), key=lambda r: (r.due_at is None, r.due_at))
    linked = await campaigns.names(session, {r.campaign_ref for r in item_rows if r.campaign_ref})
    for r in item_rows:
        r.campaign_name = linked.get(r.campaign_ref or "")
    owners = list({r.owner.id: r.owner for r in item_rows if r.owner}.values())
    return PlanMotionPage(header=_header(motion, people, my_tiles, _counts(mine, start, end)), period_label=period_mod.label(period, start, end), tiles=[_tile(t) for t in my_tiles],
                      channels=rows, items=item_rows, owners=owners, tasks_no_channel=_no_channel(mine, {c.name for c in channels if c.motion_id == motion.id}),
                      states=[PlanChoice(value=k, label=STATE_LABELS[k]) for k in STATES], works_in=[PlanChoice(value=k, label=v) for k, v in WORKS_IN.items()],
                      tool_options=tool_options(channels, my_tiles), measured_options=measured_options(channels, my_tiles))
