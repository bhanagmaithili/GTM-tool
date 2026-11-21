"""Two read models over the content sequences' runs: the periods still in progress (which step each is at, and whether that step has passed its day) and what each channel is asked
to do today. Read only; Marketing only."""
from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import UTC, datetime, time, timedelta

from fastapi import APIRouter
from sqlalchemy import select

from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_sequences import next_action, run_steps, service
from gtm.modules.events.checklist import local_due_date, zone_for
from gtm.modules.content_sequences.run_seq import seq_of
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.modules.content_sequences.models import ContentStepRecord as Step
from gtm.modules.content_sequences.schemas import ContentChannelLoad, ContentRunProgress
from gtm.modules.tasks.repo import tasks
from gtm.platform.auth import CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.types import utc_now_naive

router = APIRouter()
AGENT_BUSY = ("waiting", "queued", "failed", "needs_attention", "package_queued", "package_failed")  # states in which the agent's draft step is still the run's current step


async def _open_step_tasks(session: DbSession) -> dict[tuple[uuid.UUID, uuid.UUID], tuple[datetime | None, str | None, str | None, uuid.UUID | None]]:
    """(run, step) -> (due, program, channel, assignee) for every open task a sequence run made."""
    rows = (await session.execute(select(tasks.c.system_key, tasks.c.due_at, tasks.c.program, tasks.c.channel, tasks.c.assigned_to_id).where(tasks.c.status == "open", tasks.c.system_key.like("content_run:%")))).all()
    out = {}
    for key, due, program, channel, assignee in rows:
        _, run_id, step_id = key.split(":")
        out[(uuid.UUID(run_id), uuid.UUID(step_id))] = (due, program, channel, assignee)
    return out


def runs_stmt():
    """The runs of approved sequences, newest first. OUTER join: a run with no sequence of its own is kept (the resolver names its template), not dropped."""
    return select(Run).outerjoin(Sequence, Sequence.id == Run.sequence_id).where((Sequence.status == "approved") | Run.sequence_id.is_(None)).order_by(Run.period_start.desc()).limit(300)


@router.get("/runs/in-progress", response_model=list[ContentRunProgress])
async def list_runs_in_progress(session: DbSession, actor: CurrentActor) -> list[ContentRunProgress]:
    """Every period of an approved sequence that still has a step to do, overdue ones first. A run whose step has passed its day shows overdue here; the step's task is in its person's My day."""
    service.require_marketing(actor)
    now = utc_now_naive()
    open_tasks = await _open_step_tasks(session)
    runs = list((await session.scalars(runs_stmt())).all())
    seqs = {s.id: s for s in (await session.scalars(select(Sequence).where(Sequence.id.in_({r.sequence_id for r in runs if r.sequence_id})))).all()} if runs else {}
    steps: dict[uuid.UUID, list[Step]] = defaultdict(list)
    for st in (await session.scalars(select(Step).where(Step.sequence_id.in_(list(seqs)))
                                     .order_by(Step.sequence_id, Step.position))).all() if seqs else []:
        steps[st.sequence_id].append(st)
    own = await run_steps.rows_of(session, [r.id for r in runs])
    pieces = {p.id: p.status for p in (await session.scalars(select(Piece).where(Piece.id.in_([r.piece_id for r in runs if r.piece_id])))).all()} if runs else {}
    who = await service.people(session, *[s.owner_id for s in seqs.values()])
    out: list[ContentRunProgress] = []
    for r in runs:
        seq = seqs.get(r.sequence_id) or await seq_of(session, r)  # a run with no sequence of its own reads the template the resolver names
        if seq is None:
            continue
        mine = run_steps.effective(steps[seq.id], own.get(r.id))
        current = next((st for st in mine if (r.id, st.id) in open_tasks and not next_action.pipeline_done(st.kind, r)), None)  # a step the pipeline already did is not a person's late task, even if its task row is still open
        due, assignee = (open_tasks[(r.id, current.id)][0], open_tasks[(r.id, current.id)][3]) if current and (r.id, current.id) in open_tasks else (None, None)
        if current is None and r.agent_state in AGENT_BUSY:
            current = next((st for st in mine if st.kind == "agent"), None)
        if current is None:
            continue
        zone = await zone_for(session, assignee)
        today = now.replace(tzinfo=UTC).astimezone(zone).date()  # today in the same zone as the due day: late is never off by one in the small hours
        due_on = local_due_date(due, zone) if due else None  # the day in the assignee's own zone
        late = (today - due_on).days if due_on and due_on < today else 0
        out.append(ContentRunProgress(
            run_id=r.id, sequence_id=seq.id, sequence_name=seq.name, program=seq.program, channel=current.channel or seq.channel, period_start=r.period_start, step_position=current.position, step_total=len(mine),
            step_kind=current.kind, step_label=current.label, due_on=due_on, overdue=late > 0, days_late=late, owner=service._ref(who.get(current.user_id or seq.owner_id)), piece_id=r.piece_id,
            piece_status=pieces.get(r.piece_id), agent_state=r.agent_state, agent_message=r.agent_message))  # fmt: skip
    out.sort(key=lambda item: (not item.overdue, -item.days_late, item.period_start))
    return out


@router.get("/by-channel", response_model=list[ContentChannelLoad])
async def list_content_load_by_channel(session: DbSession, actor: CurrentActor) -> list[ContentChannelLoad]:
    """For each program and channel the approved sequences use: how many sequences, how many of their step tasks are due today or earlier (each counts as one action item), how many are late, and in how many runs."""
    service.require_marketing(actor)
    end_of_today = datetime.combine(utc_now_naive().date(), time()) + timedelta(days=1)
    start_of_today = end_of_today - timedelta(days=1)
    load: dict[tuple[str | None, str | None], dict] = defaultdict(lambda: {"sequences": 0, "due": 0, "late": 0, "runs": set()})
    for seq in (await session.scalars(select(Sequence).where(Sequence.status == "approved"))).all():
        load[(seq.program, seq.channel)]["sequences"] += 1
    for (run_id, _), (due, program, channel, _assignee) in (await _open_step_tasks(session)).items():
        if due is None or due >= end_of_today:
            continue
        row = load[(program, channel)]
        row["due"] += 1
        row["late"] += 1 if due < start_of_today else 0
        row["runs"].add(run_id)
    return [ContentChannelLoad(program=p, channel=c, sequences=v["sequences"], due_items=v["due"], overdue_items=v["late"], runs_in_progress=len(v["runs"]))
            for (p, c), v in sorted(load.items(), key=lambda kv: (kv[0][0] or "", kv[0][1] or ""))]  # fmt: skip

