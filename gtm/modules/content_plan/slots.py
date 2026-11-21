"""Content > Plan (M-2.9): slots are runs created ahead (content_sequence_runs with a slot_state), planned by an owner's brief, queued, and triggered on their day.

CREATING A SLOT NEVER STARTS PAID WORK: it makes a run row and nothing else. No piece, no task, no Studio run, and ``agent_state`` stays empty, so ``agent.start_due`` (which only picks runs waiting for
their agent) never sees it. Triggering only sets the existing 'waiting' state; the runner's own switch, the Studio slot and the pay gate then decide, exactly as for any run.
"""
from __future__ import annotations

import uuid
import logging
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content_plan import channel_flow, flag, output_goal, research, schedule
from gtm.modules.content_plan.models import ContentResearchSetRecord as ResearchSet
from gtm.modules.content_plan.schemas import ANGLES, CTAS, MAX_MOVE_DAYS, PROOF_POINTS, READERS, ResearchKeyword, SlotBrief, SlotItem, SlotList, SlotOptions, SlotOwner
from gtm.modules.content_sequences import agent, run_steps, run_template
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.modules.marketing_plan import channel_template
from gtm.platform.errors import Conflict, NotFound, Unprocessable
from gtm.platform.types import utc_now_naive

logger = logging.getLogger(__name__)

WAITING_NOTE = "Planned in Content > Plan: waiting for the agent. It drafts from the brief once the runner starts it."


async def holidays(session: AsyncSession) -> frozenset[date]:
    """Company holidays from Settings > Sequences (the list the mailbox sending rules already use); none when there are none."""
    from gtm.modules.sequences import engine, timing  # noqa: PLC0415

    return timing.window_for(await engine.settings(session), None, None).holidays


NO_TEMPLATE = "{channel}: set up and approve this channel to start slots."


def _planned(run: Run) -> date | None:
    raw = (run.brief or {}).get("planned_on") if isinstance(run.brief, dict) else None
    try:
        return date.fromisoformat(raw) if raw else None
    except ValueError:
        return None


async def _create_from_channel(session: AsyncSession, channel: str, template: list[Any], today: date, now: datetime, hols: frozenset[date], timing: list[dict] | None = None) -> dict[str, Any]:
    """New-flow path: slots hang on the channel (sequence_id NULL, channel_key set), steps snapshotted from the channel's template. Only when the channel is set up and approved, Active, and has an output goal with a start date."""
    row = await flag.channel_of(session, channel)
    if row is None:
        return {"channel": channel, "created": 0, "note": "The channel record was not found, so no slots are made."}
    ok, reason = await channel_flow.is_ready(session, row)
    if not ok:
        return {"channel": channel, "created": 0, "note": f"The channel is not set up and approved yet, so no slots are made. {reason}".strip()}
    if output_goal.status_of(row) != "active":
        return {"channel": channel, "created": 0, "note": "The channel is not Active (Paused, Draft or Parked), so no new slots are made."}
    goal = output_goal.of_channel(row)
    if goal is None or goal.starts_on is None:
        return {"channel": channel, "created": 0, "note": "The channel's output goal (units, period and start date) is not set."}
    key = flag.norm(channel)
    have = set((await session.scalars(select(Run.publish_on).where(Run.sequence_id.is_(None), Run.channel_key == key, Run.slot_state.is_not(None)))).all())
    if goal.period == output_goal.ONCE and have:  # a one-off project: its one slot exists (or was made by hand), so no more, ever
        return {"channel": channel, "created": 0, "note": "Already up to date."}
    skip = hols if goal.skip_holidays else frozenset()
    made = 0
    for day in schedule.slot_dates(goal, today, skip):
        if day in have:
            continue
        won = await session.execute(insert(Run).values(id=uuid.uuid4(), sequence_id=None, channel_key=key, period_start=today, slot_state="to_plan", publish_on=day, brief={"planned_on": day.isoformat(), **({"timing": timing} if timing else {})}, created_at=now)
                                    .on_conflict_do_nothing(index_elements=["channel_key", "publish_on"], index_where=Run.sequence_id.is_(None)).returning(Run.id))  # fmt: skip
        slot_id = won.scalar_one_or_none()
        if slot_id is not None:
            made += 1
            made_run = await session.get(Run, slot_id)
            await run_steps.snapshot(session, made_run, template)
            await retime(session, made_run, skip)
            await fill_default_cta(session, made_run, channel)
    return {"channel": channel, "created": made, "note": None if made else "Already up to date."}


async def create_ahead(session: AsyncSession, today: date, now: datetime) -> list[dict[str, Any]]:
    """Make the empty slots each new-flow channel's output goal calls for over its 'create slots ahead' window. Idempotent per (channel, publish date); returns one line per channel.
    Clean flow: slots come only from the channel's own template. A new-flow channel with no template gets a note and no slots; no sequence is ever read."""
    out: list[dict[str, Any]] = []
    hols = await holidays(session)
    on = await flag.channels_on(session)
    for channel in sorted((n for k, n in (await flag.shown_names(session)).items() if k in on), key=flag.norm):  # the channel's own name, never the matching key
        template = await channel_flow.template_steps(session, channel)
        if template is None:
            out.append({"channel": channel, "created": 0, "note": NO_TEMPLATE.format(channel=channel)})
            continue
        out.append(await _create_from_channel(session, channel, template, today, now, hols, await channel_flow.template_timing(session, channel)))
    return out


async def owner_of(session: AsyncSession, channel: str | None) -> SlotOwner | None:
    """Who runs the channel: the template's owner, else the channel's own owner person (a role-only owner has no person to show). For the Plan page's Owner filter."""
    row = await flag.channel_of(session, channel)
    if row is None:
        return None
    template = channel_template.template_of(row.setup)
    uid = (template.owner_id if template is not None else None) or row.owner_user_id
    if uid is None:
        return None
    name = (await research.names_of(session, {uid})).get(uid)
    return SlotOwner(id=uid, name=name or "") if name else None


async def _owned(session: AsyncSession, items: list[SlotItem]) -> list[SlotItem]:
    cache: dict[str, SlotOwner | None] = {}
    for item in items:
        key = flag.norm(item.channel)
        if key not in cache:
            cache[key] = await owner_of(session, item.channel)
        item.owner = cache[key]
    return items


async def add_one(session: AsyncSession, channel: str, publish_on: date, today: date, now: datetime, topic: str | None = None) -> SlotItem:
    """One slot made by hand ("Add an unplanned piece"): the same run a created-ahead slot is (no sequence, channel_key, to_plan, the template's steps copied), on a day the person picks.
    Only for a new-flow channel that is set up and approved. Makes a run row and its step copies and nothing else: no piece, no task, no agent run; that all waits for the slot's start day."""
    name = (await flag.shown_names(session)).get(flag.norm(channel)) if flag.norm(channel) in await flag.channels_on(session) else None
    if name is None:
        raise Unprocessable("The new flow is off for this channel.")
    template = await channel_flow.template_steps(session, name)
    if template is None:
        raise Unprocessable(NO_TEMPLATE.format(channel=name))
    row = await flag.channel_of(session, name)
    ok, reason = await channel_flow.is_ready(session, row)
    if not ok:
        raise Unprocessable(f"{name} is not set up and approved yet. {reason}".strip())
    hols = await holidays(session)
    if publish_on < today:
        raise Unprocessable("Pick today or a later day.")
    if not schedule.is_working(publish_on, hols):
        raise Unprocessable("Pick a working day.")
    key = flag.norm(name)
    if await session.scalar(select(Run.id).where(Run.sequence_id.is_(None), Run.channel_key == key, Run.publish_on == publish_on, Run.slot_state.is_not(None))) is not None:
        raise Unprocessable("Another slot of this channel is already on that day.")
    step_timing = await channel_flow.template_timing(session, name)
    run = Run(id=uuid.uuid4(), sequence_id=None, channel_key=key, period_start=today, slot_state="to_plan", publish_on=publish_on, brief={"planned_on": publish_on.isoformat(), "by_hand": True, **({"timing": step_timing} if step_timing else {}), **({"topic": " ".join(topic.split())} if topic and topic.strip() else {})}, created_at=now)
    try:
        async with session.begin_nested():
            session.add(run)
            await session.flush()
    except IntegrityError as exc:
        raise Unprocessable("Another slot of this channel is already on that day.") from exc
    await run_steps.snapshot(session, run, template)
    await retime(session, run, hols)
    await fill_default_cta(session, run, name)
    brief = brief_of(run)
    item = SlotItem(run_id=run.id, channel=name, sequence_name=name, publish_on=run.publish_on, planned_on=_planned(run), starts_on=run.period_start, slot_state="to_plan", brief=brief, missing=missing_of(brief, "none"), research_state="none", research_keywords=[])
    return (await _owned(session, [item]))[0]


def brief_of(run: Run) -> SlotBrief:
    raw = run.brief if isinstance(run.brief, dict) else {}
    keep = {k: raw.get(k) for k in ("topic", "keyword_source", "hand_keywords", "reader", "angle", "cta", "proof_points", "notes") if k in raw}
    return SlotBrief(**{**{"hand_keywords": [], "proof_points": []}, **{k: v for k, v in keep.items() if v is not None}}) if keep else SlotBrief()


def missing_of(brief: SlotBrief, research_state: str) -> list[str]:
    out = []
    if not (brief.topic or "").strip():
        out.append("A topic")
    if brief.keyword_source == "approved_set":
        if research_state != "approved":
            out.append("An approved keyword set from Research (or add keywords by hand)")
    elif brief.keyword_source == "hand":
        if not [k for k in brief.hand_keywords if k.strip()]:
            out.append("At least one keyword")
    else:
        out.append("A keyword set")
    if not brief.reader:
        out.append("A reader")
    if not brief.angle:
        out.append("An angle")
    return out


def validate(brief: SlotBrief) -> None:
    if brief.reader is not None and brief.reader not in READERS:
        raise Unprocessable("Pick a reader from the list.")
    if brief.angle is not None and brief.angle not in ANGLES:
        raise Unprocessable("Pick an angle from the list.")
    if brief.cta is not None and brief.cta not in CTAS:
        raise Unprocessable("Pick a call to action from the list.")
    if any(p not in PROOF_POINTS for p in brief.proof_points):
        raise Unprocessable("Proof points come from the list of approved kinds only.")


def options() -> SlotOptions:
    return SlotOptions(readers=list(READERS), angles=list(ANGLES), ctas=list(CTAS), proof_points=list(PROOF_POINTS))


async def get(session: AsyncSession, run_id: uuid.UUID) -> tuple[Run, Sequence | None]:
    run = await session.get(Run, run_id)
    if run is None or run.slot_state is None:
        raise NotFound("That slot doesn't exist.")
    seq = await session.get(Sequence, run.sequence_id) if run.sequence_id is not None else None
    if not await flag.is_on(session, run_template.channel_name(run, seq)):
        raise Conflict("The new flow is off for this channel.")
    return run, seq


def _lane(run: Run) -> tuple[str, str | None]:
    """The named state of a slot: To plan, In queue, then once started Running, Needs attention (with the reason) or Done."""
    if run.slot_state != "triggered":
        return (run.slot_state or "to_plan"), None
    if run.agent_state in ("needs_attention", "failed"):
        return "needs_attention", run.agent_message
    if run.agent_state == "waiting" and run.agent_message and run.agent_message != WAITING_NOTE:
        return "needs_attention", run.agent_message  # a start the agent refused (its input gap, a switch, a slot): shown in words, exactly as the agent said it
    if run.agent_state in ("drafted", "packaged") or run.piece_id is not None:
        return "done", None
    return "running", run.agent_message


def _item(run: Run, seq: Sequence | None, rset: ResearchSet | None, shown: dict[str, str] | None = None) -> SlotItem:
    brief = brief_of(run)
    state = rset.state if rset is not None else "none"
    lane, note = _lane(run)
    return SlotItem(lane=lane, note=note, piece_id=run.piece_id, run_id=run.id, channel=(flag.display(run_template.channel_name(run, seq)) if seq is not None else (shown or {}).get(run.channel_key or "", run.channel_key)) or "", sequence_name=run_template.sequence_name(run, seq), publish_on=run.publish_on, planned_on=_planned(run), starts_on=run.period_start, slot_state=run.slot_state,  # type: ignore[arg-type]
                    brief=brief, missing=missing_of(brief, state), research_state=state, research_keywords=[ResearchKeyword(**k) for k in (rset.keywords if rset is not None else [])])  # fmt: skip


async def listing(session: AsyncSession, *, channel: str | None = None) -> SlotList:
    """Slots of new-flow channels in a NAMED state, none ever missing: To plan (brief not complete), In queue (brief complete, not yet started) and Started (Running, Needs attention with its reason, or Done)."""
    on = await flag.channels_on(session)
    if not on:
        return SlotList(to_plan=[], in_queue=[], channels=[], notes=[])
    shown = await flag.shown_names(session)
    notes = [NO_TEMPLATE.format(channel=n) for k, n in sorted(shown.items()) if k in on and await channel_flow.template_steps(session, n) is None]  # said on the Plan page: set the channel up first
    rows = (await session.execute(select(Run, Sequence).outerjoin(Sequence, Sequence.id == Run.sequence_id).where(Run.slot_state.in_(("to_plan", "in_queue", "triggered"))).order_by(Run.publish_on, Run.period_start))).all()
    rows = [(r, s) for r, s in rows if flag.norm(run_template.channel_name(r, s)) in on]
    channels = sorted({(flag.display(s.channel) if s is not None else shown.get(r.channel_key or "", r.channel_key)) for r, s in rows if run_template.channel_name(r, s)}, key=flag.norm)
    sets = {r.run_id: r for r in (await session.scalars(select(ResearchSet).where(ResearchSet.run_id.in_([r.id for r, _ in rows])))).all()} if rows else {}
    items = await _owned(session, [_item(r, s, sets.get(r.id), shown) for r, s in rows if not channel or flag.norm(flag.display(run_template.channel_name(r, s))) == flag.norm(flag.display(channel))])
    return SlotList(to_plan=[i for i in items if i.slot_state == "to_plan"], in_queue=[i for i in items if i.slot_state == "in_queue"], started=sorted((i for i in items if i.slot_state == "triggered"), key=lambda i: i.publish_on or date.max, reverse=True)[:100],
                    channels=channels, notes=notes)


async def one(session: AsyncSession, run_id: uuid.UUID) -> SlotItem:
    run, seq = await get(session, run_id)
    return (await _owned(session, [_item(run, seq, await research.get_set(session, run.id), await flag.shown_names(session))]))[0]


async def save_brief(session: AsyncSession, run_id: uuid.UUID, brief: SlotBrief, today: date | None = None) -> SlotItem:
    run, seq = await get(session, run_id)
    if run.slot_state == "triggered" and (run.piece_id is not None or run.agent_state in ("queued", "drafted", "packaged")):
        raise Conflict("This slot has already started; its brief can't change here.")
    validate(brief)
    rset = await research.get_set(session, run.id)
    state = rset.state if rset is not None else "none"
    stored = dict(run.brief if isinstance(run.brief, dict) else {})
    data = brief.model_dump()
    data["hand_keywords"] = [" ".join(k.split()) for k in data["hand_keywords"] if k.strip()]
    run.brief = {**stored, **data}
    if run.slot_state == "triggered":  # started, but its draft has not begun (waiting, Needs attention, nothing yet): saving again re-evaluates it, so a corrected template or brief restarts it
        if not missing_of(brief, state):
            run.theme, run.notes = (brief.topic or "").strip(), _notes(brief)
        await repair_steps(session, run)
        if run.sequence_id is None and agent.agent_step((await run_template.of_run(session, run)).steps) is not None:
            run.agent_state, run.agent_message = "waiting", WAITING_NOTE
            await session.flush()
            await _begin_draft(session, run, today or utc_now_naive().date())
        await session.flush()
        return (await _owned(session, [_item(run, seq, rset, await flag.shown_names(session))]))[0]
    run.slot_state = "in_queue" if not missing_of(brief, state) else "to_plan"
    await session.flush()
    if run.slot_state == "in_queue":
        await _start_slot(session, run, seq, today or utc_now_naive().date())  # a complete brief with its approved keyword set starts the slot now, not at the daily job
    return (await _owned(session, [_item(run, seq, rset, await flag.shown_names(session))]))[0]


async def after_research(session: AsyncSession, run_id: uuid.UUID, today: date | None = None) -> None:
    """The researcher approved the keyword set: a slot whose brief was otherwise complete is now complete, so it moves In queue and starts."""
    run = await session.get(Run, run_id)
    if run is None or run.slot_state != "to_plan":
        return
    seq = await session.get(Sequence, run.sequence_id) if run.sequence_id is not None else None
    if not await flag.is_on(session, run_template.channel_name(run, seq)):
        return
    rset = await research.get_set(session, run.id)
    if not missing_of(brief_of(run), rset.state if rset is not None else "none"):
        run.slot_state = "in_queue"
        await _start_slot(session, run, seq, today or utc_now_naive().date())


async def move_date(session: AsyncSession, run_id: uuid.UUID, new_day: date) -> SlotItem:
    """The owner may move the publish date by up to 5 working days from the date the schedule gave it; every step's due date moves with it."""
    run, seq = await get(session, run_id)
    if run.slot_state == "triggered":
        raise Conflict("This slot has already started.")
    hols = await holidays(session)
    planned = _planned(run) or run.publish_on
    if planned is None or not schedule.is_working(new_day, hols):
        raise Unprocessable("Pick a working day.")
    if abs(schedule.working_days_between(planned, new_day, hols)) > MAX_MOVE_DAYS:
        raise Unprocessable(f"A slot can move by at most {MAX_MOVE_DAYS} working days from {planned.isoformat()}.")
    clash = await session.scalar(select(Run.id).where(run_template.same_channel_runs(run), Run.publish_on == new_day, Run.id != run.id, Run.slot_state.is_not(None)))
    if clash is not None:
        raise Conflict("Another slot of this channel is already on that day.")
    run.publish_on = new_day
    await retime(session, run, hols)  # every step's due date is counted from the publish date, so it moves with it
    await session.flush()
    return (await _owned(session, [_item(run, seq, await research.get_set(session, run.id), await flag.shown_names(session))]))[0]


CTA_OF = {"demo": "Book a demo", "guide": "Read the guide", "subscribe": "Subscribe", "none": "None"}  # the channel setup's Default call to action values -> the brief's labels


async def fill_default_cta(session: AsyncSession, run: Run, channel: str) -> None:
    """The channel's Default call to action (Content template section) fills the brief's CTA when the brief has none; a CTA the owner typed is never overwritten. No default set: the brief keeps its own default ("Book a demo")."""
    row = await flag.channel_of(session, channel)
    chosen = CTA_OF.get((((row.setup or {}).get("sections") or {}).get("Content template") or {}).get("default_cta")) if row is not None else None
    brief = run.brief if isinstance(run.brief, dict) else {}
    if chosen and not brief.get("cta"):
        run.brief = {**brief, "cta": chosen}  # a new dict, so the JSONB change is saved
        await session.flush()


async def retime(session: AsyncSession, run: Run, hols: frozenset[date]) -> None:
    """Set each of the run's own step rows' offset_days from the publish date and the slot's open day (period_start): the date arithmetic is schedule.timing_offsets. A run with no timing keeps its offsets."""
    timing = (run.brief or {}).get("timing") if isinstance(run.brief, dict) else None
    rows = (await run_steps.rows_of(session, [run.id])).get(run.id) or []
    if not timing or not rows or run.publish_on is None:
        return
    for row, offset in zip(rows, schedule.timing_offsets(timing, run.publish_on, run.period_start, hols), strict=False):
        if offset is not None:
            row.offset_days = offset
    await session.flush()


def _notes(brief: SlotBrief) -> str:
    lines = [f"Reader: {brief.reader}", f"Angle: {brief.angle}"]
    if brief.cta and brief.cta != "None":
        lines.append(f"Call to action: {brief.cta}")
    if brief.proof_points:
        lines.append("Proof points to use (approved only): " + ", ".join(brief.proof_points))
    if (brief.notes or "").strip():
        lines.append(f"Notes: {brief.notes.strip()}")  # type: ignore[union-attr]
    return "\n".join(lines)


async def trigger_due(session: AsyncSession, today: date, now: datetime) -> int:
    """In-queue slots (brief complete AND keyword set approved: that is what starts the draft, no date is waited for): mark them triggered, open the slot today, give the run its theme and notes from the brief, retime its steps from the publish date, and (when it has an agent Draft step) set the existing 'waiting' state.

    Nothing is queued, drafted or paid for here; ``agent.start_due`` decides, under the runner's switch and the pay gate. Returns how many slots started."""
    on = await flag.channels_on(session)
    if not on:
        return 0
    started = 0
    rows = (await session.execute(select(Run, Sequence).outerjoin(Sequence, Sequence.id == Run.sequence_id).where(Run.slot_state == "in_queue").order_by(Run.publish_on, Run.id).limit(50))).all()
    for run, seq in rows:
        if flag.norm(run_template.channel_name(run, seq)) not in on:
            continue
        started += int(await _start_slot(session, run, seq, today))
    await session.flush()
    await restart_stuck(session, today, on)
    return started


async def restart_stuck(session: AsyncSession, today: date, on: set[str]) -> int:
    """The sweep's safety net for slots with no sequence that were triggered but whose draft never began (no agent state, or still waiting, and no piece): repair their step copies from the template and start the draft,
    or put them in Needs attention with the reason. Idempotent, app-run, no data job; a journal line per run. Returns how many it looked at."""
    rows = (await session.scalars(select(Run).where(Run.slot_state == "triggered", Run.sequence_id.is_(None), Run.piece_id.is_(None), (Run.agent_state.is_(None)) | (Run.agent_state == "waiting")).order_by(Run.period_start).limit(50))).all()
    seen = 0
    for run in rows:
        if flag.norm(run_template.channel_name(run, None)) not in on:
            continue
        seen += 1
        logger.info("slot sweep: restarting the draft of slot %s (state %s)", run.id, run.agent_state)
        await repair_steps(session, run)
        if agent.agent_step((await run_template.of_run(session, run)).steps) is None:
            await _attention(session, run, "this slot has no agent Draft step, so nothing can draft it")
            continue
        if run.agent_state is None:
            run.agent_state, run.agent_message = "waiting", WAITING_NOTE
        await _begin_draft(session, run, today)
    await session.flush()
    return seen


async def repair_steps(session: AsyncSession, run: Run) -> int:
    """Re-derive each agent step's slot key on a slot's own step copy: a copy made on an earlier revision holds the template's agent name (the stub's) or nothing, which the draft machinery cannot use. Idempotent; WHICH
    agent drafts is read from the channel template by agent_binding (the hard guard), so the key is always 'pipeline'. Returns how many rows it changed."""
    changed = 0
    for row in (await run_steps.rows_of(session, [run.id])).get(run.id) or []:
        if row.kind == "agent" and row.agent not in ("pipeline", "sequence_run"):
            row.agent = "pipeline"
            changed += 1
    if changed:
        await session.flush()
    return changed


async def _attention(session: AsyncSession, run: Run, reason: str) -> None:
    """The slot says so in words: the run goes to Needs attention with the reason (Plan's lane, My day, the channel's Last problem). Never silent."""
    from gtm.modules.content_sequences import agent_gate  # lazy: keeps the worker's import order

    run.agent_state, run.agent_message = agent_gate.STATE, f"Needs attention: {reason.rstrip('.')}. Nothing was spent."
    await session.flush()


async def _start_slot(session: AsyncSession, run: Run, seq: Sequence | None, today: date) -> bool:
    """Trigger one In-queue slot: open it today, give the run its theme and notes from the brief, repair and retime its steps from the publish date and (when it has an agent Draft step) set the existing 'waiting' state.
    A slot with no sequence then starts its draft at once (_begin_draft); a slot that cannot start its draft says why (Needs attention), never silently. A brief that is no longer complete goes back to To plan. True when it started."""
    brief = brief_of(run)
    rset = await research.get_set(session, run.id)
    if missing_of(brief, rset.state if rset is not None else "none"):
        run.slot_state = "to_plan"  # the research set was withdrawn since it was queued: back to the owner
        return False
    run.slot_state, run.theme, run.notes, run.period_start = "triggered", (brief.topic or "").strip(), _notes(brief), today
    await repair_steps(session, run)
    await retime(session, run, await holidays(session))
    has_agent = agent.agent_step((await run_template.of_run(session, run)).steps) is not None
    if has_agent and run.agent_state is None:
        run.agent_state, run.agent_message = "waiting", WAITING_NOTE
    await session.flush()
    if run.sequence_id is None:  # a new-flow slot does not wait for the daily job
        if not has_agent:
            await _attention(session, run, "this slot has no agent Draft step, so nothing can draft it")
        elif run.agent_state == "waiting":
            await _begin_draft(session, run, today)
    return True


async def _begin_draft(session: AsyncSession, run: Run, today: date) -> None:
    """Start the draft of a triggered new-flow slot, by the same rules agent.start_due uses (its Starts gate, its theme), through agent.start_draft: the agent bound on the channel template drafts (the in-CRM stub needs no
    switch and spends nothing); a real Studio agent still needs the agent switch, its slot and the pay gate. Whatever stops it (no usable agent, no template, a refusal, ANY exception) puts the run in Needs attention
    with the reason: nothing is swallowed. Never touches an old sequence's run."""
    try:
        async with session.begin_nested():  # a failure rolls back its own partial writes, never the slot's trigger
            why = await _try_draft(session, run, today)
    except Exception as exc:  # noqa: BLE001 - every failure must reach a person in words
        logger.exception("slot %s: the draft could not be started", run.id)
        await _attention(session, run, f"the draft could not be started ({type(exc).__name__}: {str(exc)[:160]})")
        return
    if why and run.agent_state not in ("queued", "drafted", "packaged") and not (run.agent_state == "waiting" and run.agent_message == why):
        await _attention(session, run, why)  # (a refusal the agent already stored on the run is shown as it said it)


async def _try_draft(session: AsyncSession, run: Run, today: date) -> str | None:
    """None when the draft started or is not due yet; else why it cannot start."""
    from gtm.modules.content_sequences.run_seq import seq_of  # lazy: keeps the worker's import order

    seq = await seq_of(session, run)
    if seq is None:
        return "this slot's channel has no saved template (or it is gone), so no agent is known"
    steps = await run_steps.steps_for(session, seq.id, run)
    step = agent.agent_step(steps)
    if step is None:
        return "this slot has no agent Draft step"
    if run.period_start + timedelta(days=step.offset_days) > today or agent.theme_missing(steps, run):
        return None  # its Starts day has not come, or the theme is not in: it waits, which is not a problem
    return await agent.start_draft(session, seq, run, steps, utc_now_naive())


async def sweep(session: AsyncSession, today: date, now: datetime) -> int:
    """For the daily runner: make the slots ahead, then start the ones whose day has come. Does nothing for a channel whose new flow is off."""
    if not await flag.channels_on(session):
        return 0
    await create_ahead(session, today, now)
    return await trigger_due(session, today, now)
