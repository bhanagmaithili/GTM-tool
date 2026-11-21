"""Content > Plan (M-2.9): slots are runs created ahead (content_sequence_runs with a slot_state), planned by an owner's brief, queued, and triggered on their day.

CREATING A SLOT NEVER STARTS PAID WORK: it makes a run row and nothing else. No piece, no task, no Studio run, and ``agent_state`` stays empty, so ``agent.start_due`` (which only picks runs waiting for
their agent) never sees it. Triggering only sets the existing 'waiting' state; the runner's own switch, the Studio slot and the pay gate then decide, exactly as for any run.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content_plan import channel_flow, flag, output_goal, research, schedule
from gtm.modules.content_plan.models import ContentResearchSetRecord as ResearchSet
from gtm.modules.content_plan.schemas import ANGLES, CTAS, MAX_MOVE_DAYS, PROOF_POINTS, READERS, ResearchKeyword, SlotBrief, SlotItem, SlotList, SlotOptions
from gtm.modules.content_sequences import agent, run_steps, service
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.platform.errors import Conflict, NotFound, Unprocessable

WAITING_NOTE = "Planned in Content > Plan: waiting for the agent. It drafts from the brief once the runner starts it."


async def holidays(session: AsyncSession) -> frozenset[date]:
    """Company holidays from Settings > Sequences (the list the mailbox sending rules already use); none when there are none."""
    from gtm.modules.sequences import engine, timing  # noqa: PLC0415

    return timing.window_for(await engine.settings(session), None, None).holidays


async def sequence_for(session: AsyncSession, channel: str) -> Sequence | None:
    """The sequence a channel's slots hang on: the oldest APPROVED one for that channel, the one the old runner would use (a draft, awaiting-approval or paused sequence is never used). Plan never makes a sequence."""
    rows = (await session.scalars(select(Sequence).where(Sequence.status == "approved").order_by(Sequence.created_at, Sequence.id))).all()
    return next((s for s in rows if flag.norm(s.channel) == flag.norm(channel)), None)


NO_APPROVED = "{channel}: no approved sequence, so no slots are made. Approve this channel's sequence first."


def _planned(run: Run) -> date | None:
    raw = (run.brief or {}).get("planned_on") if isinstance(run.brief, dict) else None
    try:
        return date.fromisoformat(raw) if raw else None
    except ValueError:
        return None


async def _create_from_channel(session: AsyncSession, channel: str, template: list[Any], today: date, now: datetime, hols: frozenset[date]) -> dict[str, Any]:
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
    skip = hols if goal.skip_holidays else frozenset()
    made = 0
    for day in schedule.slot_dates(goal, today, skip):
        if day in have:
            continue
        start = schedule.shift_working(day, -schedule.LEAD_BUSINESS_DAYS, skip)
        won = await session.execute(insert(Run).values(id=uuid.uuid4(), sequence_id=None, channel_key=key, period_start=start, slot_state="to_plan", publish_on=day, brief={"planned_on": day.isoformat()}, created_at=now)
                                    .on_conflict_do_nothing(index_elements=["channel_key", "publish_on"], index_where=Run.sequence_id.is_(None)).returning(Run.id))  # fmt: skip
        slot_id = won.scalar_one_or_none()
        if slot_id is not None:
            made += 1
            await run_steps.snapshot(session, await session.get(Run, slot_id), template)
    return {"channel": channel, "created": made, "note": None if made else "Already up to date."}


async def create_ahead(session: AsyncSession, today: date, now: datetime) -> list[dict[str, Any]]:
    """Make the empty slots each new-flow channel's output goal calls for over its 'create slots ahead' window. Idempotent per (sequence, publish date); returns one line per channel."""
    out: list[dict[str, Any]] = []
    hols = await holidays(session)
    for channel in sorted(await flag.channels_on(session)):
        template = await channel_flow.template_steps(session, channel)
        if template is not None:  # the channel has its own template: slots come from its setup, never from a sequence
            out.append(await _create_from_channel(session, channel, template, today, now, hols))
            continue
        seq = await sequence_for(session, channel)
        if seq is None:
            out.append({"channel": channel, "created": 0, "note": NO_APPROVED.format(channel=channel)})
            continue
        row = await flag.channel_of(session, seq.channel)
        if row is None or output_goal.status_of(row) != "active":
            out.append({"channel": channel, "created": 0, "note": "The channel is not Active (Paused, Draft or Parked), so no new slots are made."})
            continue
        goal = output_goal.of_channel(row)
        if goal is None:
            out.append({"channel": channel, "created": 0, "note": "The channel's output goal (units and period) is not set."})
            continue
        if goal.starts_on is None:
            out.append({"channel": channel, "created": 0, "note": "The channel's output goal has no start date, so no slots are made."})
            continue
        have = set((await session.scalars(select(Run.publish_on).where(Run.sequence_id == seq.id, Run.slot_state.is_not(None)))).all())
        made = 0
        for day in schedule.slot_dates(goal, today, hols if goal.skip_holidays else frozenset()):
            if day in have:
                continue
            start = schedule.shift_working(day, -schedule.LEAD_BUSINESS_DAYS, hols if goal.skip_holidays else frozenset())
            won = await session.execute(insert(Run).values(id=uuid.uuid4(), sequence_id=seq.id, period_start=start, slot_state="to_plan", publish_on=day, brief={"planned_on": day.isoformat()}, created_at=now)
                                        .on_conflict_do_nothing(constraint="uq_content_run_period").returning(Run.id))  # fmt: skip
            slot_id = won.scalar_one_or_none()
            if slot_id is not None:
                made += 1
                await run_steps.snapshot(session, await session.get(Run, slot_id), await service.steps_of(session, seq.id))  # track H: the slot run gets its own copy of the steps (this channel is on the new flow)
        out.append({"channel": channel, "created": made, "note": None if made else "Already up to date."})
    return out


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


async def get(session: AsyncSession, run_id: uuid.UUID) -> tuple[Run, Sequence]:
    run = await session.get(Run, run_id)
    if run is None or run.slot_state is None:
        raise NotFound("That slot doesn't exist.")
    seq = await session.get(Sequence, run.sequence_id)
    if seq is None or not await flag.is_on(session, seq.channel):
        raise Conflict("The new flow is off for this channel.")
    return run, seq


def _item(run: Run, seq: Sequence, rset: ResearchSet | None) -> SlotItem:
    brief = brief_of(run)
    state = rset.state if rset is not None else "none"
    return SlotItem(run_id=run.id, channel=seq.channel, sequence_name=seq.name, publish_on=run.publish_on, planned_on=_planned(run), starts_on=run.period_start, slot_state=run.slot_state,  # type: ignore[arg-type]
                    brief=brief, missing=missing_of(brief, state), research_state=state, research_keywords=[ResearchKeyword(**k) for k in (rset.keywords if rset is not None else [])])  # fmt: skip


async def listing(session: AsyncSession, *, channel: str | None = None) -> SlotList:
    """Open slots of new-flow channels: To plan (brief not complete) and In queue (brief complete, waiting for the day). Triggered slots are past Plan."""
    on = await flag.channels_on(session)
    if not on:
        return SlotList(to_plan=[], in_queue=[], channels=[], notes=[])
    notes = [NO_APPROVED.format(channel=c) for c in sorted(on) if await sequence_for(session, c) is None]  # said on the Plan page: nothing hangs on a draft
    rows = (await session.execute(select(Run, Sequence).join(Sequence, Sequence.id == Run.sequence_id).where(Run.slot_state.in_(("to_plan", "in_queue"))).order_by(Run.publish_on, Run.period_start))).all()
    rows = [(r, s) for r, s in rows if flag.norm(s.channel) in on]
    channels = sorted({s.channel for _, s in rows if s.channel}, key=flag.norm)
    sets = {r.run_id: r for r in (await session.scalars(select(ResearchSet).where(ResearchSet.run_id.in_([r.id for r, _ in rows])))).all()} if rows else {}
    items = [_item(r, s, sets.get(r.id)) for r, s in rows if not channel or flag.norm(s.channel) == flag.norm(channel)]
    return SlotList(to_plan=[i for i in items if i.slot_state == "to_plan"], in_queue=[i for i in items if i.slot_state == "in_queue"], channels=channels, notes=notes)


async def one(session: AsyncSession, run_id: uuid.UUID) -> SlotItem:
    run, seq = await get(session, run_id)
    return _item(run, seq, await research.get_set(session, run.id))


async def save_brief(session: AsyncSession, run_id: uuid.UUID, brief: SlotBrief) -> SlotItem:
    run, seq = await get(session, run_id)
    if run.slot_state == "triggered":
        raise Conflict("This slot has already started; its brief can't change here.")
    validate(brief)
    rset = await research.get_set(session, run.id)
    state = rset.state if rset is not None else "none"
    stored = dict(run.brief if isinstance(run.brief, dict) else {})
    data = brief.model_dump()
    data["hand_keywords"] = [" ".join(k.split()) for k in data["hand_keywords"] if k.strip()]
    run.brief = {**stored, **data}
    run.slot_state = "in_queue" if not missing_of(brief, state) else "to_plan"
    await session.flush()
    return _item(run, seq, rset)


async def move_date(session: AsyncSession, run_id: uuid.UUID, new_day: date) -> SlotItem:
    """The owner may move the publish date by up to 5 working days from the date the schedule gave it; the slot's start day moves with it."""
    run, seq = await get(session, run_id)
    if run.slot_state == "triggered":
        raise Conflict("This slot has already started.")
    hols = await holidays(session)
    planned = _planned(run) or run.publish_on
    if planned is None or not schedule.is_working(new_day, hols):
        raise Unprocessable("Pick a working day.")
    if abs(schedule.working_days_between(planned, new_day, hols)) > MAX_MOVE_DAYS:
        raise Unprocessable(f"A slot can move by at most {MAX_MOVE_DAYS} working days from {planned.isoformat()}.")
    clash = await session.scalar(select(Run.id).where(Run.sequence_id == run.sequence_id, Run.publish_on == new_day, Run.id != run.id, Run.slot_state.is_not(None)))
    if clash is not None:
        raise Conflict("Another slot of this channel is already on that day.")
    start = schedule.shift_working(new_day, -schedule.LEAD_BUSINESS_DAYS, hols)
    taken = await session.scalar(select(Run.id).where(Run.sequence_id == run.sequence_id, Run.period_start == start, Run.id != run.id))
    if taken is not None:
        raise Conflict("That day clashes with another run of this channel.")
    run.publish_on, run.period_start = new_day, start
    await session.flush()
    return _item(run, seq, await research.get_set(session, run.id))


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
    """In-queue slots whose start day has come: mark them triggered, give the run its theme and notes from the brief, and (when the sequence has an agent Draft step) set the existing 'waiting' state.

    Nothing is queued, drafted or paid for here; ``agent.start_due`` decides, under the runner's switch and the pay gate. Returns how many slots started."""
    on = await flag.channels_on(session)
    if not on:
        return 0
    started = 0
    rows = (await session.execute(select(Run, Sequence).join(Sequence, Sequence.id == Run.sequence_id).where(Run.slot_state == "in_queue", Run.period_start <= today).order_by(Run.period_start).limit(50))).all()
    for run, seq in rows:
        if flag.norm(seq.channel) not in on:
            continue
        brief = brief_of(run)
        rset = await research.get_set(session, run.id)
        if missing_of(brief, rset.state if rset is not None else "none"):
            run.slot_state = "to_plan"  # the research set was withdrawn since it was queued: back to the owner
            continue
        run.slot_state, run.theme, run.notes = "triggered", (brief.topic or "").strip(), _notes(brief)
        if agent.agent_step(await service.steps_of(session, seq.id)) is not None and run.agent_state is None:
            run.agent_state, run.agent_message = "waiting", WAITING_NOTE
        started += 1
    await session.flush()
    return started


async def sweep(session: AsyncSession, today: date, now: datetime) -> int:
    """For the daily runner: make the slots ahead, then start the ones whose day has come. Does nothing for a channel whose new flow is off."""
    if not await flag.channels_on(session):
        return 0
    await create_ahead(session, today, now)
    return await trigger_due(session, today, now)
