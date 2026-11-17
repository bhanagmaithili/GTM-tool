"""The Standard strip: Rakesh's 7 points for a channel, read from what the CRM already holds. Read-only; nothing is stored or typed.

yes = the CRM shows the point is met; no = it can be met and is not yet; not_built = the CRM has no way to do it yet (publish slots, scheduled status checks), so it cannot be ticked.
One pass for every channel (a few grouped reads), never a read per channel.
"""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content.models import ContentPieceRecord
from gtm.modules.content_sequences.models import ContentStepRecord
from gtm.modules.marketing_plan import evidence, gates, shared
from gtm.modules.marketing_plan.metric_models import MetricValueRecord
from gtm.modules.marketing_plan.schemas import PlanChannelRow, PlanStandard, PlanStandardPoint
from gtm.platform.types import utc_now_naive

POINTS = (("start", "Explicit start and channel"), ("inputs", "Central inputs"), ("draft", "Agents draft"), ("chain", "Named review chain"),
          ("publish", "Tool-API execution, staged, a person makes it live"), ("status", "Status back automatically"), ("measure", "API-synced measurement"))
MEASURE_DAYS = 30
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


def publish_point(pages: list, slot_on: bool) -> PlanStandardPoint:
    """Staged by a tool, made live by a person: yes only when a page of the channel is live. Nothing built until a publish slot (Studio Publisher or Framer) is on or a page has been through one."""
    if not pages and not slot_on:
        return _p("publish", "not_built", "No publish slot is on for pages (the Studio Publisher or the Framer slot), so no page of this channel can be staged.")
    live = [p for p in pages if p.state == "live"]
    if live:
        where = f" at {live[0].url}" if live[0].url else ""
        return _p("publish", "yes", f"A page of this channel was put in the tool's staging area and a person made it live{where}.")
    if any(p.state in ("staged", "edited", "ready", "publishing") for p in pages):
        return _p("publish", "no", "A page of this channel is staged (or waiting for the click) but no person has made it live yet.")
    return _p("publish", "no", "The publish slot is on, but no page of this channel has reached staging yet." if not pages else "A page of this channel went to the tool and failed or was removed; none is live.")


def status_point(pages: list, slot_on: bool, now) -> PlanStandardPoint:
    """The tool's status read back by the hourly check, without typing: a staged page checked in the last 3 days, or a live page whose last check is within 30 days."""
    if not pages and not slot_on:
        return _p("status", "not_built", "No publish slot is on for pages, so no status check can run for this channel.")
    fresh = [p for p in pages if p.checked_at and p.state in ("staged", "edited", "live") and p.checked_at >= now - timedelta(days=evidence.STAGED_CHECK_DAYS if p.state != "live" else evidence.LIVE_CHECK_DAYS)]
    if fresh:
        newest = max(p.checked_at for p in fresh)
        return _p("status", "yes", f"The tool's status for a page of this channel was read back automatically on {newest:%-d %b %H:%M}.")
    if any(p.state in ("staged", "edited", "live") for p in pages):
        return _p("status", "no", "A page is staged or live but its status was not read back recently (the hourly check has not run on it).")
    return _p("status", "no", "No page of this channel has been staged yet, so there is no status to read back.")


def _measure_point(r: PlanChannelRow, measured: set, synced: dict, assets: dict | None = None) -> PlanStandardPoint:
    """A number for this channel from the last 30 days: typed or imported against the channel, written by the Google sync for pages of this channel, or synced by its tool's connection (a sync writes site totals, not channel rows, so its health counts)."""
    if r.id in measured:
        return _p("measure", "yes", f"A synced or entered number for this channel is from the last {MEASURE_DAYS} days.")
    found = (assets or {}).get(evidence.plain(r.name))
    if found:
        return _p("measure", "yes", f"The Google sync wrote per-page numbers for {found[0]} {'page' if found[0] == 1 else 'pages'} of this channel; the latest week starts {found[1]:%-d %b}.")
    key = gates.tool_key(r.tool)
    sync = synced.get(key) if key else None
    if sync and sync[0] and sync[2] == "ok" and sync[1] is not None and sync[1].replace(tzinfo=None) >= utc_now_naive() - timedelta(days=MEASURE_DAYS):
        return _p("measure", "yes", f"Its tool ({r.tool}) synced without error on {sync[1]:%-d %b}; its numbers arrive through that sync.")
    return _p("measure", "no", f"No number for this channel from the last {MEASURE_DAYS} days.")


def _p(key: str, state: str, why: str) -> PlanStandardPoint:
    return PlanStandardPoint(key=key, label=dict(POINTS)[key], state=state, why=why)


async def _checker(session: AsyncSession, key_of) -> dict[tuple, tuple[int, int]] | None:
    """Per (program, channel): pieces the Checker gave a verdict on, and pieces with an open flag or fail. None while the pieces do not store Checker verdicts (the column is not there yet)."""
    if not await shared.has_column(session, "content_pieces", "check_verdict"):
        return None
    rows = (await session.execute(text("SELECT program, channel, count(*) FILTER (WHERE check_verdict IS NOT NULL), "
                                       "count(*) FILTER (WHERE check_verdict IN ('flag', 'fail') AND status IN ('draft', 'in_review', 'sent_back')) FROM content_pieces GROUP BY program, channel"))).all()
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
    for prog, name, kind in (await session.execute(select(ContentPieceRecord.program, ContentPieceRecord.channel, ContentPieceRecord.kind).distinct())).all():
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
                                                                      func.bool_or(func.jsonb_array_length(ContentPieceRecord.fact_ids) > 0)).group_by(ContentPieceRecord.program, ContentPieceRecord.channel, ContentPieceRecord.kind))).all():
        have = pieces.setdefault(key_of(prog, name), {})
        have[kind] = have.get(kind, False) or bool(cited)
    cited = {k for k, v in pieces.items() if any(v.values())}  # facts cited
    if await shared.has_column(session, "content_pieces", "claim_ids"):  # approved competitor claims, when that column exists
        cited |= {key_of(prog, name) for prog, name in (await session.execute(text("SELECT DISTINCT program, channel FROM content_pieces WHERE jsonb_array_length(claim_ids) > 0"))).all()}
    checker = await _checker(session, key_of)
    recurring = {key_of(i.program, i.channel) for i in await shared.items(session) if i.recurrence and i.channel and not i.completed}
    chain_of, held = await shared.chain_state(session)
    synced = await shared.memo(session, "syncs", gates.syncs)
    proof = await evidence.pages(session, key_of)
    assets = await evidence.measured(session)
    now = utc_now_naive()
    measured = set((await session.scalars(select(MetricValueRecord.channel_id).where(MetricValueRecord.channel_id.is_not(None), MetricValueRecord.as_of >= utc_now_naive() - timedelta(days=MEASURE_DAYS)))).all())
    for r in rows:
        key = key_of(program.get(r.motion_key, r.motion_key), r.name)
        seqs = sequences.get(key, [])
        kinds = {s.piece_kind for s in seqs} | set(pieces.get(key, {}))
        started = [s for s in seqs if s.status == "approved"]
        points = [
            _p("start", "yes", "An approved content sequence sets its start and channel.") if started else
            _p("start", "yes", "A recurring action item sets its start and channel.") if key in recurring else
            _p("start", "no", "A content sequence exists but is not approved yet." if seqs else "No content sequence or recurring action item names this channel."),
            _p("inputs", "yes", "Its pieces cite approved facts.") if any(pieces.get(key, {}).values()) else _p("inputs", "no", "No piece of this channel cites approved facts yet."),
            draft_point(seqs, drafting, key, cited, checker),
        ]
        if not kinds:
            points.append(_p("chain", "no", "No content kind is known for this channel, so no approval chain applies."))
        else:
            ready = [k for k in sorted(kinds) if chain_of.get(k) and all(s.approver is not None or (s.role is not None and (s.role not in ROLE_HOLDERS or s.role in held)) for s in chain_of[k] if not s.optional)]
            points.append(_p("chain", "yes", f"The {ready[0]} approval chain has steps and every required step has someone.") if ready else
                          _p("chain", "no", "Its content kind has no approval chain, or a required step has nobody."))
        points += [publish_point(proof.pages.get(key, []), proof.slot_on), status_point(proof.pages.get(key, []), proof.slot_on, now), _measure_point(r, measured, synced, assets)]
        counts = checker.get(key, (0, 0)) if checker is not None else (None, None)
        r.standard = PlanStandard(points=points, ticks=sum(1 for p in points if p.state == "yes"), checked=counts[0], open_flags=counts[1])
