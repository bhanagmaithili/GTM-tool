"""The Standard strip: Rakesh's 7 points for a channel, read from what the CRM already holds. Read-only; nothing is stored or typed.

yes = the CRM shows the point is met; no = it can be met and is not yet; not_built = the CRM has no way to do it yet (publish slots, scheduled status checks), so it cannot be ticked.
One pass for every channel (a few grouped reads), never a read per channel.
"""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import publish, queues
from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.content_sequences.models import ContentStepRecord
from gtm.modules.marketing_plan import bindings, evidence, gates, metric_map, shared
from gtm.modules.marketing_plan.schemas import PlanChannelRow, PlanStandard, PlanStandardPoint
from gtm.platform.types import utc_now_naive

POINTS = (("start", "Explicit start and channel"), ("inputs", "Central inputs"), ("draft", "Agents draft"), ("chain", "Named review chain"),
          ("publish", "Tool-API execution, staged, a person makes it live"), ("status", "Status back automatically"), ("measure", "API-synced measurement"))
MEASURE_DAYS = 30
STUDIO_SLOT = "marketing.content_publish"
ROLE_HOLDERS = ("product", "client", "named_answerer")  # the roles an admin names a person for; account owner and author resolve per piece


def draft_point(seqs: list, drafting: set, key: tuple, cited: set, checker: dict | None) -> PlanStandardPoint:
    """Agents draft + a claims check: an agent drafting step, and what the Checker said about the channel's pieces when the CRM stores its verdicts."""
    if not any(s.id in drafting for s in seqs):
        return _p("draft", "no", "No content sequence of this channel has an agent drafting step.")
    if checker is None:
        tail = "its pieces cite approved facts or claims, checked when a piece is approved (Checker verdicts are not stored in the CRM yet)." if key in cited else "no piece of it cites approved facts or claims yet, and Checker verdicts are not stored in the CRM yet."
        return _p("draft", "yes", "A content sequence of this channel has an agent drafting step; " + tail)
    checked, flags = checker.get(key, (0, 0))
    if not checked:
        return _p("draft", "no", "An agent drafts it, but the Checker has not given a verdict on any piece of this channel yet.")
    return _p("draft", "yes", f"An agent drafts it and the Checker gave a verdict on {checked} {'piece' if checked == 1 else 'pieces'}; {flags} with an open flag or fail.")


def paths_for(r: PlanChannelRow, kinds: set[str]) -> list[tuple[str, str]]:
    """The publish paths the CRM has for this channel, from the code itself: [(slot, label)]. A tool slot that names channels takes only those; one that names none takes its kinds; the Studio Publisher takes the page kinds."""
    from gtm.modules.content.tool_publish_registry import ADAPTERS
    from gtm.modules.content_sequence_templates.plan_match import key_of as plan_key

    want = plan_key(r.name)
    matched = [a for a in ADAPTERS.values() if (want and want in {plan_key(c) for c in a.channels}) or (not a.channels and kinds & set(a.kinds))]
    out = [(a.slot, a.label) for a in matched]
    if (kinds | {k for a in matched for k in a.kinds}) & set(publish.KINDS):  # a page channel also has the Studio Publisher
        out.append((STUDIO_SLOT, "Studio Publisher"))
    return out


def _on(slot: str, ev: evidence.Evidence) -> bool:
    return ev.studio_on if slot == STUDIO_SLOT else bool(ev.slots_on.get(slot))


def publish_point(paths: list[tuple[str, str]], pages: list, ev: evidence.Evidence, kinds: set[str]) -> PlanStandardPoint:
    """Staged by a tool, made live by a person: yes only when a piece of the channel is live. Not built only when no publish path of the CRM takes this channel's content; otherwise Not yet, naming the slot."""
    if not paths:
        known = ", ".join(sorted(kinds)) or "none known yet (no sequence or piece)"
        return _p("publish", "not_built", f"No publish slot in the CRM takes this channel's content kinds ({known}).")
    label = {slot: name for slot, name in paths}
    mine = [p for p in pages if p.slot is None or p.slot in label]
    live = [p for p in mine if p.state == "live"]
    if live:
        slot = live[0].slot or STUDIO_SLOT
        return _p("publish", "yes", f"A piece of this channel was staged in {label.get(slot, slot)} (slot {slot}) and a person made it live" + (f" at {live[0].url}" if live[0].url else "") + ".")
    if any(p.state in ("staged", "edited", "ready", "publishing") for p in mine):
        slot = next(p.slot for p in mine if p.state in ("staged", "edited", "ready", "publishing")) or STUDIO_SLOT
        return _p("publish", "no", f"A piece of this channel is staged in {label.get(slot, slot)} (slot {slot}) or waiting for the click, but no person has made it live yet.")
    names = ", ".join(f"{name} (slot {slot})" for slot, name in paths)
    if any(_on(slot, ev) for slot, _ in paths):
        return _p("publish", "no", f"{names}: a slot is on, but no piece of this channel has reached it yet" + ("." if not mine else "; the ones that did failed or were removed."))
    return _p("publish", "no", f"{names}: built, but switched off, so no piece of this channel has been staged.")


def status_point(paths: list[tuple[str, str]], pages: list, ev: evidence.Evidence, now) -> PlanStandardPoint:
    """The tool's status read back by the hourly check, without typing: a staged piece checked in the last 3 days, or a live one whose last check is within 30 days."""
    if not paths:
        return _p("status", "not_built", "No publish slot takes this channel's content, so no status check can run for it.")
    label = {slot: name for slot, name in paths}
    mine = [p for p in pages if p.slot is None or p.slot in label]
    fresh = [p for p in mine if p.checked_at and p.state in ("staged", "edited", "live") and p.checked_at >= now - timedelta(days=evidence.STAGED_CHECK_DAYS if p.state != "live" else evidence.LIVE_CHECK_DAYS)]
    if fresh:
        newest = max(fresh, key=lambda p: p.checked_at)
        return _p("status", "yes", f"The status of a piece of this channel was read back automatically from {label.get(newest.slot or STUDIO_SLOT, newest.slot)} (slot {newest.slot or STUDIO_SLOT}) on {newest.checked_at:%-d %b %H:%M}.")
    if any(p.state in ("staged", "edited", "live") for p in mine):
        return _p("status", "no", "A piece is staged or live but its status was not read back recently (the hourly check has not run on it).")
    return _p("status", "no", "No piece of this channel has been staged yet (" + ", ".join(f"{n}, slot {s}" for s, n in paths) + "), so there is no status to read back.")


def measure_point(n: bindings.Numbers, now) -> PlanStandardPoint:
    """A number for this channel from the last 30 days, found the same way the grid finds it (bindings): entered or imported against it, a site-level number a rule maps to it, the Google sync's per-page numbers,
    a connected tool's sync, or the CRM's own count for a channel whose tool is the CRM."""
    recent = now - timedelta(days=MEASURE_DAYS)
    entered = [m for m in n.entered if m.as_of >= recent]
    if entered:
        return _p("measure", "yes", f"A number entered or imported for this channel ({metric_map.label(entered[0].metric_key)}, period ending {entered[0].as_of:%-d %b}) is from the last {MEASURE_DAYS} days.")
    mapped = [(m, rule) for m, rule in n.mapped if m.as_of >= recent]
    if mapped:
        m, rule = mapped[0]
        return _p("measure", "yes", f"{rule.family} numbers (site-level, period ending {m.as_of:%-d %b}, synced {m.created_at:%-d %b}) are mapped to this channel by rule: {rule.why}.")
    if n.google and n.google[1] >= recent.date():
        return _p("measure", "yes", f"The Google sync wrote per-page numbers for {n.google[0]} {'page' if n.google[0] == 1 else 'pages'} of this channel; the latest week starts {n.google[1]:%-d %b}.")
    synced = [(name, sy) for name, sy in n.syncs if sy[2] == "ok" and sy[1].replace(tzinfo=None) >= recent]
    if synced:
        return _p("measure", "yes", f"Its tool ({synced[0][0]}) synced without error on {synced[0][1][1]:%-d %b}; its numbers arrive through that sync.")
    if n.own:
        return _p("measure", "yes", "Measured automatically from the CRM's own records: " + "; ".join(label for label, _, _ in n.own) + ".")
    return _p("measure", "no", f"No number for this channel from the last {MEASURE_DAYS} days: none entered, no site-level number a rule maps to it, no synced pages, its tool has no sync, and the CRM keeps no count of its own for it.")


def inputs_point(facts_cited: bool, backlog: int, notes: int, n: bindings.Numbers) -> PlanStandardPoint:
    """Central inputs: approved facts its pieces cite, backlog ideas waiting for it, research notes on its pieces, and numbers bound to it (a sync, the CRM's own counts). Says which."""
    found = []
    if facts_cited:
        found.append("its pieces cite approved facts")
    if backlog:
        found.append(f"{backlog} backlog {'idea' if backlog == 1 else 'ideas'} suggested, accepted or scheduled for it")
    if notes:
        found.append(f"research notes on {notes} {'piece' if notes == 1 else 'pieces'}")
    if n.mapped or n.entered or n.google or n.syncs:  # the CRM's own counts are results, not inputs, so they are not listed here
        found.append("numbers are bound to it (" + ", ".join(dict.fromkeys([*(["entered numbers"] if n.entered else []), *(rule.family for _, rule in n.mapped), *(["Google per-page numbers"] if n.google else []), *(name for name, _ in n.syncs)])) + ")")
    return _p("inputs", "yes", "Inputs: " + "; ".join(found) + ".") if found else _p("inputs", "no", "No approved fact is cited by its pieces, no backlog idea or research note exists for it, and no number is bound to it.")


def _p(key: str, state: str, why: str) -> PlanStandardPoint:
    return PlanStandardPoint(key=key, label=dict(POINTS)[key], state=state, why=why)


async def _checker(session: AsyncSession, key_of) -> dict[tuple, tuple[int, int]] | None:
    """Per (program, channel): pieces the Checker gave a verdict on, and pieces with an open flag or fail. None while the pieces do not store Checker verdicts (the column is not there yet)."""
    if not await shared.has_column(session, "content_pieces", "check_verdict"):
        return None
    rows = (await session.execute(text("SELECT program, channel, count(*) FILTER (WHERE check_verdict IS NOT NULL), "
                                       "count(*) FILTER (WHERE check_verdict IN ('flag', 'fail') AND status IN ('draft', 'in_review', 'sent_back')) FROM content_pieces WHERE coalesce(title, '') !~ :test GROUP BY program, channel"), {"test": queues.TEST_TITLE})).all()  # a test piece is never counted (the rule My day uses)
    out: dict[tuple, tuple[int, int]] = {}
    for prog, name, checked, flags in rows:  # two spellings of one channel add up
        have = out.get(key_of(prog, name), (0, 0))
        out[key_of(prog, name)] = (have[0] + int(checked), have[1] + int(flags))
    return out


async def channel_kinds(session: AsyncSession) -> dict[tuple, set[str]]:
    """Per (program, channel): the content kinds it uses, from its content sequences and its pieces."""
    key_of = await shared.keyer(session)
    kinds: dict[tuple, set[str]] = {}
    for s in await shared.sequences(session):
        kinds.setdefault(key_of(s.program, s.channel), set()).add(s.piece_kind)
    for prog, name, kind in (await session.execute(select(ContentPieceRecord.program, ContentPieceRecord.channel, ContentPieceRecord.kind).where(queues.not_test()).distinct())).all():
        kinds.setdefault(key_of(prog, name), set()).add(kind)
    return kinds


async def attach(session: AsyncSession, rows: list[PlanChannelRow]) -> None:
    if not rows:
        return
    shared.reset(session)  # a new page read: everything below and in gates.attach / chain_view.attach is loaded once
    program = {m.key: (m.program_value or m.key) for m in await shared.motions(session)}
    key_of = await shared.keyer(session)
    sequences: dict[tuple, list] = {}
    for s in await shared.sequences(session):
        sequences.setdefault(key_of(s.program, s.channel), []).append(s)
    drafting = {sid for sid in (await session.scalars(select(ContentStepRecord.sequence_id).where(ContentStepRecord.kind == "agent", ContentStepRecord.agent.is_not(None)))).all()}
    pieces: dict[tuple, dict] = {}
    for prog, name, kind, n, cited in (await session.execute(select(ContentPieceRecord.program, ContentPieceRecord.channel, ContentPieceRecord.kind, func.count(),
                                                                      func.bool_or(func.jsonb_array_length(ContentPieceRecord.fact_ids) > 0)).where(queues.not_test()).group_by(ContentPieceRecord.program, ContentPieceRecord.channel, ContentPieceRecord.kind))).all():
        have = pieces.setdefault(key_of(prog, name), {})
        have[kind] = have.get(kind, False) or bool(cited)
    cited = {k for k, v in pieces.items() if any(v.values())}  # facts cited
    if await shared.has_column(session, "content_pieces", "claim_ids"):  # approved competitor claims, when that column exists
        cited |= {key_of(prog, name) for prog, name in (await session.execute(text("SELECT DISTINCT program, channel FROM content_pieces WHERE jsonb_array_length(claim_ids) > 0 AND coalesce(title, '') !~ :test"), {"test": queues.TEST_TITLE})).all()}
    checker = await _checker(session, key_of)
    recurring = {key_of(i.program, i.channel) for i in await shared.items(session) if i.recurrence and i.channel and not i.completed}
    chain_of, held = await shared.chain_state(session)
    proof = await evidence.pages(session, key_of)
    nums = await shared.memo(session, "bindings", lambda s: bindings.load(s, rows))  # the same numbers the grid reads
    now = utc_now_naive()
    backlog: dict = {}
    if await gates._has(session, "marketing_backlog_items"):
        backlog = {cid: n for cid, n in (await session.execute(text("SELECT channel_id, count(*) FROM marketing_backlog_items WHERE status IN ('suggested', 'accepted', 'scheduled') GROUP BY channel_id"))).all()}
    notes: dict[tuple, int] = {}
    if await gates._has(session, "content_tool_publishes"):
        for prog, name, n in (await session.execute(text("SELECT p.program, p.channel, count(DISTINCT p.id) FROM content_tool_publishes t JOIN content_pieces p ON p.id = t.piece_id WHERE t.details ? 'research_notes' AND coalesce(p.title, '') !~ :test GROUP BY p.program, p.channel"), {"test": queues.TEST_TITLE})).all():
            notes[key_of(prog, name)] = notes.get(key_of(prog, name), 0) + n
    for r in rows:
        key = key_of(program.get(r.motion_key, r.motion_key), r.name)
        seqs = sequences.get(key, [])
        kinds = {s.piece_kind for s in seqs} | set(pieces.get(key, {}))
        started = [s for s in seqs if s.status == "approved"]
        n = nums[r.id]
        points = [
            _p("start", "yes", "An approved content sequence sets its start and channel.") if started else
            _p("start", "yes", "A recurring action item sets its start and channel.") if key in recurring else
            _p("start", "yes", f"A connected tool runs it: {n.syncs[0][0]} is on and last synced {n.syncs[0][1][1]:%-d %b}.") if n.syncs else
            _p("start", "no", "A content sequence exists but is not approved yet." if seqs else "No approved content sequence, recurring action item or connected tool with a sync names this channel."),
            inputs_point(any(pieces.get(key, {}).values()), int(backlog.get(r.id, 0)), notes.get(key, 0), n),
            draft_point(seqs, drafting, key, cited, checker),
        ]
        if not kinds:
            points.append(_p("chain", "no", "No content kind is known for this channel, so no approval chain applies."))
        else:
            ready = [k for k in sorted(kinds) if chain_of.get(k) and all(s.approver is not None or (s.role is not None and (s.role not in ROLE_HOLDERS or s.role in held)) for s in chain_of[k] if not s.optional)]
            points.append(_p("chain", "yes", f"The {ready[0]} approval chain has steps and every required step has someone.") if ready else
                          _p("chain", "no", "Its content kind has no approval chain, or a required step has nobody."))
        paths = paths_for(r, kinds)
        points += [publish_point(paths, proof.pages.get(key, []), proof, kinds), status_point(paths, proof.pages.get(key, []), proof, now), measure_point(n, now)]
        counts = checker.get(key, (0, 0)) if checker is not None else (None, None)
        r.standard = PlanStandard(points=points, ticks=sum(1 for p in points if p.state == "yes"), checked=counts[0], open_flags=counts[1])
