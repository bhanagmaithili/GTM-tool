"""The channel grid's columns read from the live records (Rakesh, 19 Nov: every column comes from actual data, not from text typed once).

One read-only pass after the Standard and the gates: it fills ``row.live``. The stored plan values stay on the row as the fallback and are never changed. A person's decision states
(parked, blocked with a reason, experiment, built but off, see Events, needs build) stay final; every other state is what the facts give, and the recorded word is shown beside it when it differs.
Grouped reads, never one read per channel. Raising a task when the two disagree is a write and is not done here.
"""
from __future__ import annotations

import uuid
from collections import Counter
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.events.models import EventApprovalRecord, EventRecord
from gtm.modules.marketing_plan import evidence, gates, metric_map, page_numbers, program_match, shared, works_in_facts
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


def _tool(r: PlanChannelRow, kinds: set[str], slot_on: bool, synced: dict) -> PlanLiveSource:
    parts: list[str] = []
    source, as_of = None, None
    if r.tool and r.tool.lower().startswith("crm"):
        parts.append(f"{r.tool}: inside the CRM, no connection needed")
        source = "the CRM itself"
    elif r.tool:
        found = gates.tool_matches(r.tool)
        if not found:
            parts.append(f"{r.tool}: no connection exists for it in the CRM, numbers come by hand or import")
        for needle, key in found:
            name, sync = needle.title().replace("Ga4", "GA4").replace("G2", "G2"), synced.get(key)
            if sync is None:
                parts.append(f"{name}: no connection is set up yet")
            elif not sync[0]:
                parts.append(f"{name}: connection switched off")
            elif sync[1] is None:
                parts.append(f"{name}: connected, never synced")
                source = source or "tool connection"
            else:
                parts.append(f"{name}: connected, last sync {sync[1]:%-d %b}{'' if sync[2] == 'ok' else f' ({sync[2] or 'no status'})'}")
                source, as_of = "tool connection", max(as_of, sync[1]) if as_of else sync[1]
    if slot_on and kinds & PAGE_KINDS:
        parts.append("a publish slot is on for its pages")
        source = source or "publish slot"
    if parts:
        return PlanLiveSource(text="; ".join(parts), source=source, as_of=as_of)
    return PlanLiveSource(missing="No tool is named, no connection matches it and no publish slot is on for this channel.")


def _facts(seqs: list, items: list, pieces: list, start: datetime, end: datetime, now: datetime, numbers_at: datetime | None = None, event_waits: str | None = None) -> tuple[str, str, int, str | None]:
    """(state, reason, output count, output words) from the records. numbers_at is the latest bound evidence that is not a piece or a task: a tool sync, an entered or imported number, Google per-page numbers.

    posted_at is not set by the tool path, so output counts a piece posted, approved or staged in the tool in the period."""
    recent = now - timedelta(days=RECENT_DAYS)
    in_period = lambda t: t is not None and start <= t < end  # noqa: E731
    posted = [p for p in pieces if in_period(p.posted_at)]
    staged = [p for p in pieces if p not in posted and p.publish_state in ("staged", "live") and in_period(p.publish_checked_at)]
    approved = [p for p in pieces if p not in posted and p not in staged and in_period(p.approved_at)]
    done = [i for i in items if i.completed and in_period(i.done_at)]
    words = [w for w in (_n(len(posted), "piece") + " posted" if posted else None, _n(len(staged), "piece") + " staged in the tool" if staged else None,
                         _n(len(approved), "piece") + " approved" if approved else None, _n(len(done), "task") + " done" if done else None) if w]
    count = len(posted) + len(staged) + len(approved) + len(done)
    waiting_pieces, waiting_tasks = [p for p in pieces if p.status == "in_review"], [i for i in items if i.awaiting_approval and not i.completed]
    overdue = [i for i in items if i.overdue]
    fresh_numbers = numbers_at is not None and numbers_at >= recent
    if event_waits:  # approvals in the Events module wait on someone: that is Waiting approval whatever else is on record
        return "waiting_approval", event_waits, count, ", ".join(words) or None
    active = [p for p in pieces if (p.posted_at or p.approved_at or p.created_at or recent) >= recent] or [i for i in items if i.completed and i.done_at and i.done_at >= recent]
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
    bits = [b for b in (_n(len(seqs), "content sequence") if seqs else None, _n(len(pieces), "piece") if pieces else None, f"{_n(len([i for i in items if not i.completed]), 'open task')}" if items else None) if b]
    return "planned", f"{', '.join(bits)} on record, nothing made or done in {RECENT_DAYS} days.", 0, None


def _bucket(records: list, name_of, program_of) -> dict[str, list]:
    out: dict[str, list] = {}
    for rec in records:
        out.setdefault(program_match.channel_key(name_of(rec), loose=True), []).append(rec)
    return out


def _mine(bucket: dict[str, list], r: PlanChannelRow, same_name: dict[str, list], program_of, canon, motion_program: str) -> list:
    """Records filed under this channel's name (matched loosely: '(5)' or a shorter note is ignored). The program only separates two channels that share a name; a blank program fits either."""
    key = program_match.channel_key(r.name, loose=True)
    found = bucket.get(key, [])
    if len(same_name.get(key, [])) > 1:
        found = [x for x in found if not program_of(x) or canon(program_of(x)) == motion_program]
    return found


async def attach(session: AsyncSession, rows: list[PlanChannelRow], people: dict[uuid.UUID, PersonRef], start: datetime, end: datetime) -> None:
    if not rows:
        return
    now = utc_now_naive()
    canon = await program_match.canon(session)
    program = {m.key: (m.program_value or m.key) for m in await shared.motions(session)}
    same_name: dict[str, list] = {}
    for r in rows:
        same_name.setdefault(program_match.channel_key(r.name, loose=True), []).append(r)
    seq_b = _bucket(await shared.sequences(session), lambda x: x.channel, None)
    item_b = _bucket([i for i in await shared.items(session) if i.channel], lambda x: x.channel, None)
    piece_rows = (await session.execute(select(ContentPieceRecord.program, ContentPieceRecord.channel, ContentPieceRecord.kind, ContentPieceRecord.status, ContentPieceRecord.owner_id, ContentPieceRecord.author_id,
                                                ContentPieceRecord.posted_at, ContentPieceRecord.approved_at, ContentPieceRecord.created_at, ContentPieceRecord.publish_state, ContentPieceRecord.publish_checked_at))).all()
    piece_b = _bucket(list(piece_rows), lambda x: x.channel, None)
    synced = await shared.memo(session, "syncs", gates.syncs)
    slot_on = (await evidence.pages(session, await shared.keyer(session))).slot_on
    google = await evidence.measured(session)
    page_totals = {r.name: await page_numbers.for_channel(session, r.name) for r in rows if evidence.plain(r.name) in google}  # only the channels that have synced pages (a few Search Console channels), each 2 to 3 small queries; done once here, not inside the loop
    # Numbers: entered against a channel, or site-level rows mapped to a channel by the rules in metric_map (the rows carry no channel)
    latest: dict[str, MetricValueRecord] = {}
    for m in (await session.scalars(select(MetricValueRecord).order_by(MetricValueRecord.as_of.desc(), MetricValueRecord.created_at.desc()))).all():
        latest.setdefault(f"{m.channel_id}:{m.metric_key}", m)
    evidence_of: dict[uuid.UUID, list[tuple[MetricValueRecord, metric_map.Rule | None]]] = {}
    by_loose = [(program_match.channel_key(r.name, loose=True), r) for r in rows]
    for m in latest.values():
        if m.channel_id is not None:
            evidence_of.setdefault(m.channel_id, []).append((m, None))
            continue
        rule = metric_map.rule_for(m.metric_key)
        target = next((r for k, r in by_loose if rule and k.startswith(rule.channel)), None) if rule else None
        if target is not None:
            evidence_of.setdefault(target.id, []).append((m, rule))
    waiting_events: dict[uuid.UUID, list[str]] = {}
    for kind, etype, eformat, n in (await session.execute(select(EventApprovalRecord.kind, EventRecord.type, EventRecord.format, func.count()).join(EventRecord, EventRecord.id == EventApprovalRecord.event_id).where(
            EventApprovalRecord.status.in_(("waiting", "more_info")), EventApprovalRecord.workspace != "partnerships", EventRecord.workspace != "partnerships").group_by(EventApprovalRecord.kind, EventRecord.type, EventRecord.format))).all():
        wanted = metric_map.approval_channel(kind, etype, eformat)
        target = next((r for k, r in by_loose if wanted and k.startswith(wanted)), None)
        if target is not None:
            waiting_events.setdefault(target.id, []).append(f"{n} {kind} {'approval' if n == 1 else 'approvals'}")
    for r in rows:
        motion_program = program.get(r.motion_key, r.motion_key)
        s_, i_, p_ = (_mine(b, r, same_name, lambda x: x.program, canon, motion_program) for b in (seq_b, item_b, piece_b))
        syncs = [(needle, synced[key]) for needle, key in gates.tool_matches(r.tool) if key in synced and synced[key][0] and synced[key][1]]  # connected tools that have synced
        live = PlanLive()
        live.owner, live.owner_source = _owner(s_, i_, p_, people)
        if live.owner and r.owner and r.owner.id != live.owner.id:
            live.owner_plan = r.owner
        ev = sorted(evidence_of.get(r.id, []), key=lambda t: t[0].as_of, reverse=True)
        found = google.get(evidence.plain(r.name))
        own = [(m, rule) for m, rule in ev if rule is None]  # a site-level number mapped by rule is shown, but it is not this channel's own activity: it never makes the channel On track
        seen = [t for t in (own[0][0].as_of if own else None,
                            datetime(found[1].year, found[1].month, found[1].day) if found else None,
                            *(sy[1].replace(tzinfo=None) for _, sy in syncs)) if t]
        state, why, live.output_count, live.output_text = _facts(s_, i_, p_, start, end, now, max(seen) if seen else None,
                                                                   ("Events module: " + ", ".join(waiting_events[r.id]) + " wait for an approver.") if r.id in waiting_events else None)
        live.works_in_status, live.works_in_why = _works_in(r, s_, i_, p_, bool(syncs) or bool(found) or bool(ev))
        live.works_in_status_label = WORKS_IN_STATUS_LABELS.get(live.works_in_status or "")
        live.tool = _tool(r, {p.kind for p in p_} | {x.piece_kind for x in s_}, slot_on, synced)
        sources: list[str] = []
        latest_at: datetime | None = None
        entered = [(m, rule) for m, rule in ev if rule is None]
        mapped = [(m, rule) for m, rule in ev if rule is not None]
        if entered:
            sources.append(f"{_n(len(entered), 'number')} entered or imported against this channel, latest {entered[0][0].as_of:%-d %b} ({metric_map.label(entered[0][0].metric_key)}, {entered[0][0].source})")
        for family in dict.fromkeys(rule.family for _, rule in mapped):
            fam = [(m, rule) for m, rule in mapped if rule.family == family]
            sources.append(f"{family}: {_n(len(fam), 'number')}, latest {fam[0][0].as_of:%-d %b}; mapped to this channel by rule: {fam[0][1].why}")
        if found:
            sources.append(f"Google sync: per-page Search Console and GA4 numbers for {_n(found[0], 'page')}, latest week from {found[1]:%-d %b}")
        for needle, sy in syncs:
            sources.append(f"{needle.title()} sync, last {sy[1]:%-d %b} ({sy[2] or 'no status'})")
        latest_at = max([m.as_of for m, _ in ev] + seen) if (ev or seen) else None
        missing = "Nothing is bound: no number entered for this channel, no site-level number that a rule maps to it, no synced pages of it, and its tool has no sync here."
        live.measured_by = PlanLiveSource(text="; ".join(sources), source="live records", as_of=latest_at) if sources else PlanLiveSource(missing=missing)
        if ev:
            shown = ev[:3]
            how = "entered against this channel" if shown[0][1] is None else f"{shown[0][1].family}, mapped by rule (site-level)"
            live.result = PlanLiveSource(text="; ".join(f"{metric_map.label(m.metric_key)} {m.value.normalize():f}{(' ' + m.unit) if m.unit else ''}" for m, _ in shown), source=f"{how}, {shown[0][0].source}", as_of=shown[0][0].as_of)
        elif found:
            numbers = page_totals[r.name]
            if numbers.pages and numbers.week_start:
                live.result = PlanLiveSource(text=f"{numbers.total_nonbrand_clicks:g} non-brand clicks across {_n(len(numbers.pages), 'page')}, week of {numbers.week_start:%-d %b}", source="Search Console via the Google sync", as_of=datetime(numbers.as_of.year, numbers.as_of.month, numbers.as_of.day) if numbers.as_of else None)
        if not live.result.text:
            live.result = PlanLiveSource(missing=missing if not sources else "A source is bound, but it has written no number for this channel yet.")
        if r.state in DECISIONS:
            live.state, live.state_label, live.state_reason, live.state_final = r.state, STATE_LABELS.get(r.state, r.state), r.state_reason, True
            if state in ("on_track", "at_risk") and r.state in ("parked", "blocked"):
                live.facts_state_label = f"{STATE_LABELS[state]}: {why}"
        else:
            live.state, live.state_label, live.state_reason = state, STATE_LABELS[state], why
            if r.state != state:
                live.state_recorded_label = STATE_LABELS.get(r.state, r.state)
                if r.state == "waiting_approval":
                    live.state_reason = f"{live.state_reason} No record of its approval exists yet (the plan says Waiting approval)."
        r.group = group_of(live.state)
        r.live = live
