"""The channel grid's columns read from the live records (Rakesh, 19 Nov: every column comes from actual data, not from text typed once).

One read-only pass after the Standard and the gates: it fills ``row.live``. The stored plan values stay on the row as the fallback and are never changed. A person's decision states
(parked, blocked with a reason, experiment, built but off, see Events, needs build) stay final; every other state is what the facts give, and the recorded word is shown beside it when it differs.
Grouped reads, never one read per channel. Raising a task when the two disagree is a write and is not done here.
"""
from __future__ import annotations

import uuid
from collections import Counter
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.marketing_plan import evidence, gates, page_numbers, shared, works_in_facts
from gtm.modules.marketing_plan.metric_models import MetricValueRecord
from gtm.modules.marketing_plan.schemas import PlanChannelRow, PlanLive, PlanLiveSource
from gtm.modules.marketing_plan.vocabulary import STATE_LABELS, WORKS_IN_STATUS_LABELS, group_of
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive

DECISIONS = frozenset({"parked", "blocked", "experiment", "built_off", "needs_build", "see_events"})  # a person's call: the facts never overwrite it
RECENT_DAYS = 30
PAGE_KINDS = frozenset({"page", "article", "comparison_page"})


def _n(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _top(ids: list[uuid.UUID | None]) -> uuid.UUID | None:
    found = Counter(i for i in ids if i)
    return found.most_common(1)[0][0] if found else None


def _owner(seqs: list, items: list, pieces: list, people: dict[uuid.UUID, PersonRef]) -> tuple[PersonRef | None, str | None]:
    approved = [s for s in seqs if s.status == "approved" and s.owner_id in people]
    if approved:
        return people[approved[0].owner_id], f"owner of the content sequence '{approved[0].name}'"
    any_seq = [s for s in seqs if s.owner_id in people]
    if any_seq:
        return people[any_seq[0].owner_id], f"owner of the content sequence '{any_seq[0].name}' (not approved yet)"
    held = _top([i.owner_id for i in items if not i.completed and i.owner_id in people])
    if held:
        return people[held], "holds most of its open tasks"
    author = _top([p.owner_id or p.author_id for p in pieces if (p.owner_id or p.author_id) in people])
    return (people[author], "holds or wrote most of its pieces") if author else (None, None)


def _works_in(r: PlanChannelRow, seqs: list, items: list, pieces: list, synced_tool: bool) -> tuple[str | None, str]:
    """Code path (works_in_facts) AND rows for this channel: exists = both, partly = built but nothing of this channel there yet, needs_build = not built."""
    code = works_in_facts.status_of(r.works_in or "")
    if code is None:
        return None, "No place is named for the owner."
    if code != "exists":
        return code, "The place is not fully built in the CRM."
    rows: dict[str, tuple[int, str] | None] = {
        "content_sequence": (len(seqs), f"{_n(len(seqs), 'content sequence')} of this channel"),
        "review_send": (len(pieces), f"{_n(len(pieces), 'piece')} of this channel in Review and send"),
        "my_day": (len(items), f"{_n(len(items), 'task')} filed under this channel"),
        "events_checklist": ((r.pointer.checklist_total if r.pointer else 0), f"{r.pointer.checklist_total if r.pointer else 0} checklist items"),
        "outside": (1 if synced_tool else 0, "a connected tool or numbers pulled in for this channel"),
    }
    held = rows.get(r.works_in or "")
    if held is None:
        return "exists", "Built; rows are not counted per channel for this place."
    return ("exists", f"Built, and holds {held[1]}.") if held[0] else ("partly", "Built, but nothing of this channel is in it yet.")


def _tool(r: PlanChannelRow, kinds: set[str], slot_on: bool, synced: dict, now: datetime) -> PlanLiveSource:
    key = gates.tool_key(r.tool)
    sync = synced.get(key) if key else None
    parts: list[str] = []
    source, as_of = None, None
    if r.tool:
        if r.tool.lower().startswith("crm"):
            parts.append(f"{r.tool}: inside the CRM, no connection needed")
            source = "the CRM itself"
        elif key is None:
            parts.append(f"{r.tool}: no connection in the CRM, numbers come by hand or import")
        elif sync is None or not sync[0]:
            parts.append(f"{r.tool}: not connected, or its sync is off")
        elif sync[1] is None:
            parts.append(f"{r.tool}: connected, not synced yet")
        else:
            parts.append(f"{r.tool}: connected, last sync {sync[1]:%-d %b}{'' if sync[2] == 'ok' else f' ({sync[2] or 'no status'})'}")
            source, as_of = "tool connection", sync[1]
    if slot_on and kinds & PAGE_KINDS:
        parts.append("a publish slot is on for its pages")
        source = source or "publish slot"
    if parts:
        return PlanLiveSource(text="; ".join(parts), source=source, as_of=as_of)
    return PlanLiveSource(missing="No tool is named, no connection matches it and no publish slot is on for this channel.")


def _facts(seqs: list, items: list, pieces: list, start: datetime, end: datetime, now: datetime, numbers_at: datetime | None = None) -> tuple[str, str, int, str | None]:
    """(state, reason, output count, output words) from the records. numbers_at is the latest bound evidence that is not a piece or a task: a tool sync, an entered or imported number, Google per-page numbers."""
    recent = now - timedelta(days=RECENT_DAYS)
    posted = [p for p in pieces if p.posted_at and start <= p.posted_at < end]
    approved = [p for p in pieces if p.approved_at and start <= p.approved_at < end and not (p.posted_at and start <= p.posted_at < end)]
    done = [i for i in items if i.completed and i.done_at and start <= i.done_at < end]
    words = [w for w in (_n(len(posted), "piece") + " posted" if posted else None, _n(len(approved), "piece") + " approved" if approved else None, _n(len(done), "task") + " done" if done else None) if w]
    count = len(posted) + len(approved) + len(done)
    waiting_pieces, waiting_tasks = [p for p in pieces if p.status == "in_review"], [i for i in items if i.awaiting_approval and not i.completed]
    overdue = [i for i in items if i.overdue]
    active = [p for p in pieces if (p.posted_at or p.approved_at or p.created_at or recent) >= recent] or [i for i in items if i.completed and i.done_at and i.done_at >= recent]
    fresh_numbers = numbers_at is not None and numbers_at >= recent
    if not seqs and not pieces and not items:
        if numbers_at is None:
            return "not_started", "No content sequence, piece, task, tool sync or number is on record for this channel.", 0, None
        if fresh_numbers:
            return "on_track", f"Numbers pulled in, last {numbers_at:%-d %b}.", 0, None
        return "stalled", f"No new numbers since {numbers_at:%-d %b}.", 0, None
    if waiting_pieces or waiting_tasks or any(s.status == "awaiting_approval" for s in seqs):
        n = len(waiting_pieces) + len(waiting_tasks)
        return "waiting_approval", f"{_n(n, 'piece or task') if n else 'A content sequence'} wait for an approver.", count, ", ".join(words) or None
    if overdue:
        return "at_risk", f"{_n(len(overdue), 'task')} overdue.", count, ", ".join(words) or None
    if any(s.status == "approved" for s in seqs) and not count and not active and not fresh_numbers:
        return "stalled", f"An approved content sequence, but nothing made or done in {RECENT_DAYS} days.", 0, None
    if count or active or fresh_numbers:
        return "on_track", ", ".join(words) + " this period." if words else (f"Numbers pulled in, last {numbers_at:%-d %b}." if fresh_numbers and not active else f"Work in the last {RECENT_DAYS} days, nothing overdue."), count, ", ".join(words) or None
    return "planned", "Set up, nothing has run yet.", 0, None


async def attach(session: AsyncSession, rows: list[PlanChannelRow], people: dict[uuid.UUID, PersonRef], start: datetime, end: datetime) -> None:
    if not rows:
        return
    now = utc_now_naive()
    key_of = await shared.keyer(session)
    program = {m.key: (m.program_value or m.key) for m in await shared.motions(session)}
    seqs: dict[tuple, list] = {}
    for s in await shared.sequences(session):
        seqs.setdefault(key_of(s.program, s.channel), []).append(s)
    items: dict[tuple, list] = {}
    for i in await shared.items(session):
        if i.channel:
            items.setdefault(key_of(i.program, i.channel), []).append(i)
    pieces: dict[tuple, list] = {}
    for p in (await session.execute(select(ContentPieceRecord.program, ContentPieceRecord.channel, ContentPieceRecord.kind, ContentPieceRecord.status, ContentPieceRecord.owner_id, ContentPieceRecord.author_id,
                                           ContentPieceRecord.posted_at, ContentPieceRecord.approved_at, ContentPieceRecord.created_at))).all():
        pieces.setdefault(key_of(p.program, p.channel), []).append(p)
    synced = await shared.memo(session, "syncs", gates.syncs)
    slot_on = (await evidence.pages(session, key_of)).slot_on
    google = await evidence.measured(session)
    entered: dict[uuid.UUID, MetricValueRecord] = {}
    for m in (await session.scalars(select(MetricValueRecord).where(MetricValueRecord.channel_id.is_not(None)).order_by(MetricValueRecord.as_of.desc(), MetricValueRecord.created_at.desc()))).all():
        entered.setdefault(m.channel_id, m)
    page_totals = {r.name: await page_numbers.for_channel(session, r.name) for r in rows if evidence.plain(r.name) in google}  # only the channels that have synced pages (a few Search Console channels), each 2 to 3 small queries; done once here, not inside the loop
    for r in rows:
        key = key_of(program.get(r.motion_key, r.motion_key), r.name)
        s_, i_, p_ = seqs.get(key, []), items.get(key, []), pieces.get(key, [])
        tool_key = gates.tool_key(r.tool)
        sync = synced.get(tool_key) if tool_key else None
        live = PlanLive()
        # Owner
        live.owner, live.owner_source = _owner(s_, i_, p_, people)
        if live.owner and r.owner and r.owner.id != live.owner.id:
            live.owner_plan = r.owner
        # Actual output and state
        seen = [t for t in (entered[r.id].as_of if r.id in entered else None,
                            (lambda w: datetime(w[1].year, w[1].month, w[1].day))(google[evidence.plain(r.name)]) if evidence.plain(r.name) in google else None,
                            sync[1].replace(tzinfo=None) if sync and sync[0] and sync[1] else None) if t]
        state, why, live.output_count, live.output_text = _facts(s_, i_, p_, start, end, now, max(seen) if seen else None)
        # Owner works it in
        live.works_in_status, live.works_in_why = _works_in(r, s_, i_, p_, bool(sync and sync[0] and sync[1]) or evidence.plain(r.name) in google or r.id in entered)
        live.works_in_status_label = WORKS_IN_STATUS_LABELS.get(live.works_in_status or "")
        # Tool
        live.tool = _tool(r, {p.kind for p in p_} | {x.piece_kind for x in s_}, slot_on, synced, now)
        # Measured by, and the result
        sources: list[str] = []
        latest: datetime | None = None
        got = entered.get(r.id)
        if got:
            sources.append(f"{got.metric_key.replace('_', ' ')} entered or imported against this channel ({got.source})")
            latest = got.as_of
        found = google.get(evidence.plain(r.name))
        if found:
            sources.append(f"Google sync: per-page Search Console and GA4 numbers for {_n(found[0], 'page')}, latest week from {found[1]:%-d %b}")
            latest = max(latest, datetime(found[1].year, found[1].month, found[1].day)) if latest else datetime(found[1].year, found[1].month, found[1].day)
        if sync and sync[0] and sync[1]:
            sources.append(f"{r.tool} sync, last {sync[1]:%-d %b} ({sync[2] or 'no status'})")
            latest = max(latest, sync[1].replace(tzinfo=None)) if latest else sync[1].replace(tzinfo=None)
        missing = "Nothing is bound: no number entered for this channel, no synced pages of it, and its tool has no sync here."
        live.measured_by = PlanLiveSource(text="; ".join(sources), source="live records", as_of=latest) if sources else PlanLiveSource(missing=missing)
        if got:
            live.result = PlanLiveSource(text=f"{got.value.normalize():f}{(' ' + got.unit) if got.unit else ''} ({got.metric_key.replace('_', ' ')})", source=got.source, as_of=got.as_of)
        elif found:
            numbers = page_totals[r.name]
            if numbers.pages and numbers.week_start:
                live.result = PlanLiveSource(text=f"{numbers.total_nonbrand_clicks:g} non-brand clicks across {_n(len(numbers.pages), 'page')}, week of {numbers.week_start:%-d %b}", source="Search Console via the Google sync", as_of=datetime(numbers.as_of.year, numbers.as_of.month, numbers.as_of.day) if numbers.as_of else None)
        if not live.result.text:
            live.result = PlanLiveSource(missing=missing if not sources else "A source is bound, but it has written no number for this channel yet.")
        # State: a person's decision stays final; the facts replace any other word
        if r.state in DECISIONS:
            live.state, live.state_label, live.state_reason, live.state_final = r.state, STATE_LABELS.get(r.state, r.state), r.state_reason, True
            if state in ("on_track", "at_risk") and r.state in ("parked", "blocked"):
                live.facts_state_label = f"{STATE_LABELS[state]}: {why}"
        else:
            live.state, live.state_label, live.state_reason = state, STATE_LABELS[state], why
            if r.state != state:
                live.state_recorded_label = STATE_LABELS.get(r.state, r.state)
        r.group = group_of(live.state)
        r.live = live
