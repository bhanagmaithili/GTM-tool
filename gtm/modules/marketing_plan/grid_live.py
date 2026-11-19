"""The channel grid's columns read from the live records (Rakesh, 19 Nov: every column comes from actual data, not from text typed once).

One read-only pass after the Standard and the gates: it fills ``row.live``. The stored plan values stay on the row as the fallback and are never changed. A person's decision states
(parked, blocked with a reason, experiment, built but off, see Events, needs build) stay final; every other state is what the facts give, and the recorded word is shown beside it when it differs.
Grouped reads, never one read per channel. Raising a task when the two disagree is a write and is not done here.
"""
from __future__ import annotations

import uuid
from collections import Counter
from datetime import datetime, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.events.models import EventApprovalRecord, EventRecord
from gtm.modules.marketing_plan import evidence, gates, metric_map, own_records, page_numbers, program_match, shared, works_in_facts
from gtm.modules.marketing_plan.metric_models import MetricValueRecord
from gtm.modules.marketing_plan.schemas import PlanChannelRow, PlanLive, PlanLiveSource
from gtm.modules.marketing_plan.vocabulary import STATE_LABELS, WORKS_IN_STATUS_LABELS, group_of
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive

DISPLAY = {"linkedin": "LinkedIn", "linkedin ads": "LinkedIn Ads", "youtube": "YouTube", "ga4": "GA4", "g2": "G2", "beacontrack": "BeaconTrack", "brevo": "Brevo", "framer": "Framer", "reddit": "Reddit", "reddit ads": "Reddit Ads",
           "google ads": "Google Ads", "campaign manager": "Campaign Manager", "search console": "Search Console", "zoom": "Zoom"}
ALIASES = {"campaign manager": "LinkedIn Ads"}  # a tool named by its product name that is served by a connection of another name: the connection is named, so 'switched off' is not read as a connection of its own name
DECISIONS = frozenset({"parked", "blocked", "experiment", "built_off", "needs_build", "see_events"})  # a person's call: the facts never overwrite it
RECENT_DAYS = 30
PIECE_LOOKBACK_DAYS = 400  # a piece untouched for longer, and not open work, no longer says anything about a channel's state this period; the read stays bounded as pieces pile up
OPEN_PIECE_STATUSES = ("draft", "in_review", "sent_back")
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
    linked = len(seqs) + len(pieces) + len(items)
    for untracked in ("email_sequences", "inbound", "signals"):  # no table ties these places to a channel: what is linked to the channel (sequences, pieces, tasks) is the evidence
        rows[untracked] = (linked, f"{_n(linked, 'record')} linked to this channel (sequences, pieces, tasks)")
    held = rows.get(r.works_in or "")
    if held is None:
        return "exists", "Built."
    return ("exists", f"Built, and holds {held[1]}.") if held[0] else ("partly", "Built, but nothing of this channel is linked to a record.")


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
            name, sync = DISPLAY.get(needle, needle.title()), synced.get(key)
            if needle in ALIASES:
                name = f"{name} (the {ALIASES[needle]} connection)"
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


def _facts(seqs: list, items: list, pieces: list, start: datetime, end: datetime, now: datetime, numbers_at: datetime | None = None, event_waits: str | None = None, blocked_by: str | None = None, mapped_note: str | None = None, own_note: str | None = None) -> tuple[str, str, int, str | None]:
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
    if waiting_pieces or waiting_tasks or any(s.status == "awaiting_approval" for s in seqs):
        n = len(waiting_pieces) + len(waiting_tasks)
        return "waiting_approval", f"{_n(n, 'piece or task') if n else 'A content sequence'} wait for an approver.", count, ", ".join(words) or None
    if overdue:
        return "at_risk", f"{_n(len(overdue), 'task')} overdue.", count, ", ".join(words) or None
    if blocked_by and not pieces and not any(i.completed for i in items) and numbers_at is None:  # nothing made or done, and the tool it needs is not connected: computed, so it turns into a normal state once it is connected
        return "blocked", f"{blocked_by} not connected, and nothing has been made or done yet.", 0, None
    if not seqs and not pieces and not items:
        if numbers_at is None:
            if mapped_note:
                return "not_started", f"Only a site-level number is mapped to it ({mapped_note}); no sequence, piece, task or tool sync of its own is on record.", 0, None
            if own_note:
                return "not_started", f"Only counts the CRM keeps for it are linked ({own_note}); no sequence, piece, task or tool sync of its own is on record.", 0, None
            return "not_started", "No content sequence, piece, task, tool sync or number is on record for this channel.", 0, None
        if fresh_numbers:
            return "on_track", f"Numbers pulled in, last {numbers_at:%-d %b}.", 0, None
        return "stalled", f"No new numbers since {numbers_at:%-d %b}.", 0, None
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
                                                ContentPieceRecord.posted_at, ContentPieceRecord.approved_at, ContentPieceRecord.created_at, ContentPieceRecord.publish_state, ContentPieceRecord.publish_checked_at).where(
        or_(ContentPieceRecord.status.in_(OPEN_PIECE_STATUSES), *(col >= now - timedelta(days=PIECE_LOOKBACK_DAYS) for col in (ContentPieceRecord.updated_at, ContentPieceRecord.created_at, ContentPieceRecord.approved_at, ContentPieceRecord.posted_at, ContentPieceRecord.publish_checked_at)))))).all()
    piece_b = _bucket(list(piece_rows), lambda x: x.channel, None)
    synced = await shared.memo(session, "syncs", gates.syncs)
    slot_on = (await evidence.pages(session, await shared.keyer(session))).slot_on
    google = await evidence.measured(session)
    page_totals = {r.name: await page_numbers.for_channel(session, r.name) for r in rows if evidence.plain(r.name) in google}  # only the channels that have synced pages (a few Search Console channels), each 2 to 3 small queries; done once here, not inside the loop
    # Numbers: entered against a channel, or site-level rows mapped to a channel by the rules in metric_map (the rows carry no channel)
    latest: dict[str, MetricValueRecord] = {}
    for m in (await session.scalars(select(MetricValueRecord).distinct(MetricValueRecord.channel_id, MetricValueRecord.metric_key).order_by(
            MetricValueRecord.channel_id, MetricValueRecord.metric_key, MetricValueRecord.as_of.desc(), MetricValueRecord.created_at.desc()))).all():  # the latest row per channel and key, chosen in the query
        latest[f"{m.channel_id}:{m.metric_key}"] = m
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
    own_cache: dict = {}
    for r in rows:
        motion_program = program.get(r.motion_key, r.motion_key)
        s_, i_, p_ = (_mine(b, r, same_name, lambda x: x.program, canon, motion_program) for b in (seq_b, item_b, piece_b))
        syncs = [(needle, synced[key]) for needle, key in gates.tool_matches(r.tool) if key in synced and synced[key][0] and synced[key][1]]  # connected tools that have synced
        live = PlanLive()
        held, held_source = _owner(s_, i_, p_, people)
        if r.owner:  # the plan's named owner wins: a sequence or task is often just created by whoever set it up (an admin), which says nothing about who owns the channel
            live.owner, live.owner_source = r.owner, "the plan's owner"
            if held and held.id != r.owner.id:
                live.owner_records = f"{held.name} ({held_source})"
        else:
            live.owner, live.owner_source = held, held_source
        ev = sorted(evidence_of.get(r.id, []), key=lambda t: t[0].as_of, reverse=True)
        found = google.get(evidence.plain(r.name))
        own = [(m, rule) for m, rule in ev if rule is None]  # a site-level number mapped by rule is shown, but it is not this channel's own activity: it never makes the channel On track
        seen = [t for t in (own[0][0].as_of if own else None,
                            datetime(found[1].year, found[1].month, found[1].day) if found else None,
                            *(sy[1].replace(tzinfo=None) for _, sy in syncs)) if t]
        mapped_now = sorted([(m, rule) for m, rule in ev if rule is not None], key=lambda t: -t[0].as_of.timestamp())
        mapped_note = ", ".join(f"{metric_map.label(m.metric_key)} {m.value.normalize():f}" for m, _ in mapped_now[:2]) or None
        own = await own_records.lines_for(session, program_match.channel_key(r.name, loose=True), own_cache)  # the CRM's own counts for a channel whose tool is the CRM
        own_note = ", ".join(f"{label} {value.normalize():f}" for label, value, _ in own) or None
        connectable = gates.tool_matches(r.tool)
        off = [DISPLAY.get(n, n.title()) for n, k in connectable if k not in synced or not synced[k][0]]
        blocked_by = ", ".join(off) if connectable and len(off) == len(connectable) else None  # every tool it names that can connect is off or has no connection
        state, why, live.output_count, live.output_text = _facts(s_, i_, p_, start, end, now, max(seen) if seen else None,
                                                                   ("Events module: " + ", ".join(waiting_events[r.id]) + " wait for an approver.") if r.id in waiting_events else None, blocked_by, mapped_note, own_note)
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
            sources.append(f"{family}: {_n(len(fam), 'number')}, for the period ending {fam[0][0].as_of:%-d %b}, synced {fam[0][0].created_at:%-d %b}; mapped to this channel by rule: {fam[0][1].why}")
        if found:
            sources.append(f"Google sync: per-page Search Console and GA4 numbers for {_n(found[0], 'page')}, week ending {found[1] + timedelta(days=6):%-d %b}" + (f", synced {found[2]:%-d %b}" if found[2] else ""))
        if own:
            sources.append("CRM records, by rule: " + "; ".join(dict.fromkeys(what for _, _, what in own)))
        for needle, sy in syncs:
            sources.append(f"{DISPLAY.get(needle, needle.title())} sync, last {sy[1]:%-d %b} ({sy[2] or 'no status'})")
        latest_at = max([m.as_of for m, _ in ev] + seen) if (ev or seen) else None
        missing = "No number exists in the CRM for this: none entered for this channel, no site-level number that a rule maps to it, no synced pages of it, its tool has no sync here, and the CRM keeps no count of its own for it. Only a person can measure it (type it in Edit tiles and numbers)."
        live.measured_by = PlanLiveSource(text="; ".join(sources), source="live records", as_of=latest_at) if sources else PlanLiveSource(missing=missing)
        if ev:
            lead = next((rule.lead for _, rule in ev if rule is not None and rule.lead), ())
            shown = sorted(ev, key=lambda t: (lead.index(t[0].metric_key) if t[0].metric_key in lead else len(lead), -t[0].as_of.timestamp()))[:3]
            how = "entered against this channel" if shown[0][1] is None else f"{shown[0][1].family}, mapped by rule (site-level)"
            text = "; ".join(f"{metric_map.label(m.metric_key)} {m.value.normalize():f}{(' ' + m.unit) if m.unit else ''}" for m, _ in shown)
            sent = next((m.value for m, _ in ev if m.metric_key == "brevo_30d_sent"), None)
            if sent is not None and sent == 0:  # a real zero, said as one: Brevo read fine but no campaign went out in the 30 days it reports on
                text += " (Brevo reports no campaign sent in the last 30 days, so these zeros are real, not a mapping gap)"
            live.result = PlanLiveSource(text=text, source=f"{how}, {shown[0][0].source}", as_of=shown[0][0].as_of, synced_at=shown[0][0].created_at)
        elif found:
            numbers = page_totals[r.name]
            if numbers.pages and numbers.week_start:
                live.result = PlanLiveSource(text=f"{numbers.total_nonbrand_clicks:g} non-brand clicks across {_n(len(numbers.pages), 'page')}, week of {numbers.week_start:%-d %b}", source="Search Console via the Google sync", as_of=datetime(numbers.as_of.year, numbers.as_of.month, numbers.as_of.day) if numbers.as_of else None, synced_at=found[2])
        if not live.result.text and own:  # no feed: the CRM's own counts are the honest result, labelled with what they count
            live.result = PlanLiveSource(text="; ".join(f"{label} {value.normalize():f}" for label, value, _ in own), source="counted live from the CRM's own records (rule): " + "; ".join(dict.fromkeys(what for _, _, what in own)))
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
