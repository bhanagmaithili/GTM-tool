"""GET /content-sequences/rows: the Sequences page. One row per sequence, built by the shared next-action rule (next_action.py) so this page, My day and Review & send cannot disagree.
Read only; Marketing only."""
from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import UTC, date

from fastapi import APIRouter
from sqlalchemy import select

from gtm.modules.content import chains, competitor, roles
from gtm.modules.content.models import ContentPieceEventRecord as Event
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_sequences import next_action, plain_names, run_steps, service
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.modules.content_sequences.models import ContentStepRecord as Step
from gtm.modules.content_sequences.rows_schemas import ApprovalLine, RowAction, SequencePageRow, SequencePageRows, StepStrip
from gtm.modules.events.checklist import local_due_date, zone_for
from gtm.modules.tasks.repo import tasks
from gtm.platform.auth import Actor, CurrentActor
from gtm.platform.db import DbSession
from gtm.platform.types import utc_now_naive

router = APIRouter()
TEST_WORDS = ("test", "verify", "dummy", "sandbox")  # a sequence named like this is a test one: hidden unless asked for


def is_test(name: str) -> bool:
    return any(word in name.lower() for word in TEST_WORDS)


async def approvals_of(session: DbSession, seq: Sequence, kind_chain: list, held: dict, who: dict) -> ApprovalLine:
    """One source: the kind's chain in Approval settings. A kind with no chain falls back to the sequence's own approver, and says so."""
    if kind_chain:
        people, note = [], None
        for step in kind_chain:
            name = step.approver.name if step.approver else held[step.role].name if step.role in held else None
            if name is None and step.role == "client":
                note = "client sign-off: not named yet"
            elif name is None and step.role and not step.optional:
                name = roles.WORDS.get(step.role, step.role)
            if name:
                people.append(name)
        return ApprovalLine(people=people, source="approval_settings", note=note)
    own = [who[i].name for i in (seq.approver_id, seq.second_approver_id) if i in who]
    own = own or [roles.WORDS.get(r, r) for r in (seq.approver_role, seq.second_approver_role) if r]
    return ApprovalLine(people=own, source="sequence" if own else "none")


async def page_today(session: DbSession) -> date:
    """Today in the team's zone (the workspace zone, else India's), the same for every viewer. It used to be the viewer's own zone, so a step due on the edge of the three-day window read "on track" for one
    person and "waiting" for another, and the chips disagreed."""
    return utc_now_naive().replace(tzinfo=UTC).astimezone(await zone_for(session, None)).date()


async def build(session: DbSession, actor: Actor, today: date | None = None) -> SequencePageRows:
    seqs = list((await session.scalars(select(Sequence).order_by(Sequence.name))).all())
    now_day = today or await page_today(session)  # one day for everyone: late, due soon and the chips are a property of the sequence, never of who is looking
    ids = [s.id for s in seqs]
    items = {i.id: i for i in await service.items(session, actor, seqs, now_day)}
    steps: dict[uuid.UUID, list[Step]] = defaultdict(list)
    for st in (await session.scalars(select(Step).where(Step.sequence_id.in_(ids)).order_by(Step.sequence_id, Step.position))).all() if ids else []:
        steps[st.sequence_id].append(st)
    latest: dict[uuid.UUID, Run] = {}
    for r in (await session.scalars(select(Run).where(Run.sequence_id.in_(ids)).order_by(Run.period_start))).all() if ids else []:
        latest[r.sequence_id] = r  # ascending: the last one written is the newest period
    own = await run_steps.rows_of(session, [r.id for r in latest.values()])  # Phase 1 track H: a run made on a new-flow channel reads its own copy of the steps; no rows = the sequence's steps, untouched
    for sid, r in latest.items():
        steps[sid] = run_steps.effective(steps[sid], own.get(r.id))
    pieces = {p.id: p for p in (await session.scalars(select(Piece).where(Piece.id.in_([r.piece_id for r in latest.values() if r.piece_id])))).all()} if latest else {}
    open_by_key = {}
    for tid, key, due, assignee in (await session.execute(select(tasks.c.id, tasks.c.system_key, tasks.c.due_at, tasks.c.assigned_to_id).where(tasks.c.status == "open", tasks.c.system_key.like("content_run:%")))).all():
        _, run_id, step_id = key.split(":")
        open_by_key[(uuid.UUID(run_id), uuid.UUID(step_id))] = (tid, due, assignee)
    submitted = {}
    for pid, at in (await session.execute(select(Event.piece_id, Event.created_at).where(Event.piece_id.in_(list(pieces)), Event.kind == "submitted").order_by(Event.created_at))).all() if pieces else []:
        submitted[pid] = at
    rivals = await competitor.values(session, list(pieces.values())) if pieces else {}
    chain_by_kind, held = await chains.view(session), await chains.holders_view(session)
    who = await service.people(session, *[i for s in seqs for i in (s.owner_id, s.approver_id, s.second_approver_id)], *[p.owner_id for p in pieces.values()], *[p.approver_id for p in pieces.values()], *[p.author_id for p in pieces.values()], *[st.user_id for v in steps.values() for st in v])
    zones: dict = {}
    from gtm.modules.marketing_plan import items as plan_items, program_match  # lazy: the plan imports this module

    overdue_by_channel: dict[str, int] = defaultdict(int)
    for name, n in (await plan_items.overdue_by_channel(session)).items():  # one grouped count, not every plan item
        overdue_by_channel[program_match.channel_key(name, loose=True)] += n
    rows: list[tuple[tuple, SequencePageRow]] = []
    for s in seqs:
        item, mine, run = items[s.id], steps[s.id], latest.get(s.id)
        piece = pieces.get(run.piece_id) if run and run.piece_id else None
        open_tasks = {}
        for st in mine:
            if run and (run.id, st.id) in open_by_key:
                tid, due, assignee = open_by_key[(run.id, st.id)]
                if assignee not in zones:
                    zones[assignee] = await zone_for(session, assignee)
                open_tasks[st.id] = next_action.OpenTask(tid, local_due_date(due, zones[assignee]) if due else None, assignee)
        names = {k: v.name for k, v in who.items()}
        issues = len(piece.check_issues or []) if piece is not None and piece.check_verdict in ("flag", "fail") else 0
        facts = next_action.Facts(seq=s, steps=mine, run=run, piece=piece, tasks=open_tasks, names=names, today=now_day, submitted_at=submitted.get(piece.id) if piece else None, rival_missing=bool(piece) and piece.id not in rivals, checker_items=issues, viewer_id=actor.user_id)
        if s.status == "paused":
            res = next_action.Resolved("on_track", "Paused.", "No new pieces are made.", states=["todo"] * len(mine))
            state, group = "paused", "on_track"
        elif s.status in ("draft", "awaiting_approval"):
            res = next_action.Resolved("on_track", "Not running." if s.status == "draft" else "Waiting for approval.", "Draft sequence: nothing is made until it is approved." if s.status == "draft" else f"{(who[s.approver_id].name if s.approver_id in who else 'The approver')} approves the sequence before it runs.", states=["todo"] * len(mine))
            state, group = ("draft", "hidden") if s.status == "draft" else ("awaiting_approval", "needs_person")
        else:
            res = next_action.resolve(facts)
            state = res.state
            group = "needs_person" if state in ("late", "due_soon", "waiting") else "on_track"
        person = res.who
        can_take = bool(actor.is_admin or (person is not None and person == actor.user_id))
        action = RowAction(target="task", task_id=res.task_id) if res.task_id else RowAction(target="piece", piece_id=piece.id, focus=res.focus) if piece is not None and group != "hidden" and s.status == "approved" else None
        approvals = await approvals_of(session, s, chain_by_kind.get(s.piece_kind) or [], held, who)
        row = SequencePageRow(
            id=s.id, name=s.name, channel=plain_names.plain(s.channel), piece_kind=s.piece_kind, state=state, group=group, headline=res.headline, sentence=res.sentence, owner=item.owner, who=service._ref(who.get(person)) if person else None,
            run_id=run.id if run else None, period_start=run.period_start if run else None, how_often=item.channel_target or service_rhythm(s), how_often_from_channel=item.rhythm_from_channel, channel_id=item.channel_id, next_piece=item.next_due, approvals=approvals, step_position=res.position, step_total=len(mine),
            step_label=res.label, steps=[StepStrip(position=st.position, label=next_action.plain_step(st), who=names.get(st.user_id or s.owner_id), state=(res.states[i] if i < len(res.states) else "todo")) for i, st in enumerate(mine)],
            due_on=res.due_on, days_late=res.days_late, piece_id=piece.id if piece else None, action=action, can_take_action=can_take and action is not None and group == "needs_person", can_edit=item.can_edit or actor.is_admin, is_test=is_test(s.name))  # fmt: skip
        late_tasks = overdue_by_channel.get(program_match.channel_key(s.channel, loose=True), 0) if s.channel else 0
        if late_tasks and state not in ("late", "paused", "draft"):
            row.channel_note = f"Its channel ({row.channel}) has {late_tasks} overdue {'task' if late_tasks == 1 else 'tasks'} that {'is not a step' if late_tasks == 1 else 'are not steps'} of this sequence. The Control panel counts {'it' if late_tasks == 1 else 'them'} against the channel."
        order = {"late": 0, "due_soon": 1, "waiting": 2}.get(state, 3)
        rows.append(((order, -res.days_late, res.due_on or date.max, item.next_due or date.max, s.name), row))
    rows.sort(key=lambda pair: pair[0])
    out = [r for _, r in rows]
    shown = [r for r in out if r.group != "hidden" and not r.is_test]
    return SequencePageRows(rows=out, late=sum(r.state == "late" for r in shown), waiting=sum(r.state in ("due_soon", "waiting", "awaiting_approval") for r in shown),
                        on_track=sum(r.group == "on_track" for r in shown), hidden=len(out) - len(shown))  # fmt: skip


def service_rhythm(seq: Sequence) -> str | None:
    """The sequence's own rhythm in words, for a channel with no target."""
    return {"weekly": "1 per week", "monthly": "1 per month"}.get(seq.rhythm) or (f"Every {seq.interval_days} days" if seq.interval_days else None)


@router.get("/rows", response_model=SequencePageRows)
async def list_sequence_rows(session: DbSession, actor: CurrentActor) -> SequencePageRows:
    """The Sequences page: where each sequence stands this period, in two groups (needs a person, on track), and where Take action opens. Marketing only."""
    service.require_marketing(actor)
    return await build(session, actor)
