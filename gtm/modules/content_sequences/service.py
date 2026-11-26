"""Content sequences: the rhythm's periods, who may do what, the approval path, and the read models. Nothing here posts or sends anything."""
from __future__ import annotations

import calendar
import uuid
from datetime import date, datetime, timedelta
from types import SimpleNamespace

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.advocacy import case_study_clients
from gtm.modules.content import bell, chains, one_row, roles
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content.service import require_marketing  # noqa: F401  (every endpoint starts with it)
from gtm.modules.events.checklist import due_at_for
from gtm.modules.content_sequences import next_action
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.modules.content_sequences.models import ContentStepRecord as Step
from gtm.modules.marketing_plan import target
from gtm.modules.marketing_plan.access import is_marketing_admin
from gtm.modules.marketing_plan.models import ChannelRecord
from gtm.modules.content_sequences.schemas import ContentRunItem, ContentSequenceDetail, ContentSequenceItem, ContentStep as StepOut
from gtm.modules.tasks.repo import tasks
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import Conflict, Forbidden, NotFound, Unprocessable
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive

S1_KINDS = ("theme_request", "agent", "review", "approve", "publish", "share_kit")  # measuring comes later (S3)
TASK_SOURCE = "content_sequence"
SHARE_KIT_ASK = "Put the approved piece into the Share kit (Marketing > Share kit), then post it to the staff Chat space with Post to Chat. Nothing is posted until you press it."


STEP_TITLES = {"theme_request": "Give the theme for", "agent": "Draft", "review": "Review", "approve": "Approve", "publish": "Publish and mark as posted:", "share_kit": "Share kit for"}


def step_title(seq: Sequence, kind: str, label: str | None, period: date) -> str:
    return f"{seq.name}: {label}"[:500] if label else f"{STEP_TITLES.get(kind, kind)} {seq.name} ({period.isoformat()})"[:500]


def step_description(seq: Sequence, kind: str, note: str | None) -> str | None:
    """A theme task says what the sequence's theme request asks for (the standard wording when it has none); any note follows it."""
    ask = (seq.theme_request or "").strip() if kind == "theme_request" else ""
    if kind == "share_kit":
        ask = SHARE_KIT_ASK
    return "\n\n".join(p for p in (ask, note) if p) or None


async def make_step_task(session: AsyncSession, seq: Sequence, run: Run, st: Step, period: date, now: datetime, note: str | None = None) -> None:
    """The Marketing task for one step of one run. Keyed on the run and the step, so making it twice makes one. X-11: a review/approve/publish step whose run has its piece in Review & send
    makes no task (the piece is the row); theme_request and the agent's failure Draft task are still made."""
    if one_row.ONE_ROW and st.kind in one_row.PIECE_ROW_KINDS and run.piece_id is not None:
        return
    key = task_key(run.id, st.id)
    if await session.scalar(select(tasks.c.id).where(tasks.c.system_key == key)) is not None:
        return
    if st.kind == "theme_request" and seq.piece_kind == "case_study":  # D39-2: the theme request offers only customers whose case-study permission is in force
        note = "\n\n".join(p for p in (note, case_study_clients.sentence(await case_study_clients.names(session))) if p)
    task_id = uuid.uuid4()
    who = st.user_id or seq.owner_id
    due_at = await due_at_for(session, who, period + timedelta(days=st.offset_days))  # the END of the day in the assignee's own zone, not midnight UTC
    await session.execute(tasks.insert().values(
        id=task_id, entity_type="marketing", entity_id=task_id, task_type="manual", title=step_title(seq, st.kind, st.label, period), description=step_description(seq, st.kind, note), status="open", priority="medium", source=TASK_SOURCE,
        system_key=key, due_at=due_at, assigned_to_id=who, created_by_id=seq.owner_id, program=seq.program, channel=st.channel or seq.channel,
        approver_id=(st.approver_id or seq.approver_id) if st.kind == "approve" else None, created_at=now, updated_at=now, workspace=workspace.MARKETING,
        action_payload={"theme": {"run_id": str(run.id), "sequence": seq.name, "program": seq.program, "channel_name": st.channel or seq.channel, "period": period.isoformat()}} if st.kind == "theme_request" else None))  # fmt: skip
    if st.kind == "theme_request":
        await bell.notify_theme_needed(session, SimpleNamespace(id=task_id, assigned_to_id=who, channel=st.channel or seq.channel))


def task_key(run_id: uuid.UUID, step_id: uuid.UUID) -> str:
    return f"content_run:{run_id}:{step_id}"


def add_months(day: date, months: int) -> date:
    index = day.month - 1 + months
    year, month = day.year + index // 12, index % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


class Cadence:
    """What the runner needs to place a sequence's periods: its own Repeats, or the channel's Target output when the channel has one (X-9).

    3 per week is a run every 2 days, 1 per fortnight every 14, 1 per month a calendar month; once is one run on the start date. Several a day are not made."""

    def __init__(self, seq: Sequence, channel: ChannelRecord | None = None) -> None:
        self.start_date, self.status, self.rhythm, self.interval_days = seq.start_date, seq.status, seq.rhythm, seq.interval_days
        self.from_channel = bool(channel and target.label(channel.target_count, channel.target_per))
        if channel is not None and self.from_channel:
            if channel.target_per == "once":
                self.rhythm, self.interval_days = "once", None
            elif (channel.target_count, channel.target_per) == (1, "month"):
                self.rhythm, self.interval_days = "monthly", None
            else:
                self.rhythm, self.interval_days = "custom", target.days_between(channel.target_count, channel.target_per)


async def cadence(session: AsyncSession, seq: Sequence) -> Cadence:
    return Cadence(seq, await target.of_channel(session, seq.program, seq.channel))


def period_after(seq: Sequence | Cadence, start: date, k: int) -> date:
    """The start of period number k (0 = the first one). A once cadence has only period 0."""
    if seq.rhythm == "once":
        return start if k == 0 else date.max
    if seq.rhythm == "monthly":
        return add_months(start, k)
    return start + timedelta(days=k * (7 if seq.rhythm == "weekly" else (seq.interval_days or 7)))


def latest_period(seq: Sequence | Cadence, today: date) -> date | None:
    """The newest period that has started by today: a missed week does not pile up, only the latest is made."""
    if seq.start_date > today:
        return None
    k = 0
    while period_after(seq, seq.start_date, k + 1) <= today:
        k += 1
    return period_after(seq, seq.start_date, k)


def next_due(seq: Sequence | Cadence, today: date) -> date | None:
    if seq.status != "approved":
        return None
    if seq.rhythm == "once":
        return seq.start_date if seq.start_date > today else None
    k = 0
    while period_after(seq, seq.start_date, k) <= today:
        k += 1
    return period_after(seq, seq.start_date, k)


def may_edit(actor: Actor, seq: Sequence) -> bool:
    return actor.is_admin or is_marketing_admin(actor) or actor.user_id in (seq.owner_id, seq.created_by_id)


def reviews_own(actor: Actor, seq: Sequence) -> bool:
    """Whoever owns a sequence may not approve it, unless they are an admin (same rule as a content piece)."""
    return actor.user_id == seq.owner_id and not actor.is_admin


def current_approver(seq: Sequence) -> uuid.UUID | None:
    """Whose turn it is: the approver first, then the second approver when there is one."""
    return seq.second_approver_id if seq.approval_stage == 1 else seq.approver_id


def may_decide(actor: Actor, seq: Sequence) -> bool:
    return actor.is_admin or actor.user_id == current_approver(seq)


def _can(actor: Actor, seq: Sequence) -> tuple[bool, bool, bool]:
    edit = may_edit(actor, seq)
    submit = edit and seq.status in ("draft", "paused") and (seq.approver_id is not None or seq.approver_role is not None)
    approve = may_decide(actor, seq) and not reviews_own(actor, seq) and seq.status == "awaiting_approval"
    return edit, submit, approve


async def resolve_approvers(session: AsyncSession, seq: Sequence) -> None:
    """On Send for approval: a role becomes the person who holds it now; two approvers must be two people."""
    held = await chains.holders(session)
    for who, role, label in (("approver_id", "approver_role", "approver"), ("second_approver_id", "second_approver_role", "second approver")):
        name = getattr(seq, role)
        if name is None:
            continue
        found = await roles.resolve(session, name, holders=held)
        if found is None:
            raise Unprocessable(f"The {label} is {roles.WORDS[name]}, and nobody is named for that role yet. Ask an admin to set it in Review and send > Approval settings.")
        setattr(seq, who, found)
    if seq.approver_id is None:
        raise Unprocessable("Pick who approves it first.")
    if seq.second_approver_id is not None and seq.second_approver_id == seq.approver_id:
        raise Unprocessable("The second approver has to be someone other than the first.")


async def people(session: AsyncSession, *ids: uuid.UUID | None) -> dict[uuid.UUID, UserRecord]:
    wanted = {i for i in ids if i}
    return {u.id: u for u in (await session.scalars(select(UserRecord).where(UserRecord.id.in_(wanted)))).all()} if wanted else {}


def _ref(row: UserRecord | None) -> PersonRef | None:
    return PersonRef(id=row.id, name=row.name) if row else None


async def get(session: AsyncSession, sequence_id: uuid.UUID) -> Sequence:
    seq = await session.get(Sequence, sequence_id)
    if seq is None:
        raise NotFound("That sequence doesn't exist.")
    return seq


async def steps_of(session: AsyncSession, sequence_id: uuid.UUID) -> list[Step]:
    return list((await session.scalars(select(Step).where(Step.sequence_id == sequence_id).order_by(Step.position))).all())


async def items(session: AsyncSession, actor: Actor, seqs: list[Sequence], today: date) -> list[ContentSequenceItem]:
    who = await people(session, *[i for s in seqs for i in (s.owner_id, s.approver_id, s.second_approver_id)])
    ids = [s.id for s in seqs]
    counts = dict((await session.execute(select(Step.sequence_id, func.count()).where(Step.sequence_id.in_(ids)).group_by(Step.sequence_id))).all()) if ids else {}
    last = dict((await session.execute(select(Run.sequence_id, func.max(Run.period_start)).where(Run.sequence_id.in_(ids)).group_by(Run.sequence_id))).all()) if ids else {}
    chans: dict = {}
    out = []
    for s in seqs:
        edit, submit, approve = _can(actor, s)
        if (s.program, s.channel) not in chans:
            chans[(s.program, s.channel)] = await target.of_channel(session, s.program, s.channel)
        ch = chans[(s.program, s.channel)]
        out.append(ContentSequenceItem(
            id=s.id, name=s.name, channel=s.channel, program=s.program, piece_kind=s.piece_kind, theme_request=s.theme_request, persona=s.persona, motion=s.motion, rhythm=s.rhythm, interval_days=s.interval_days, start_date=s.start_date, status=s.status,
            owner=_ref(who.get(s.owner_id)), approver=_ref(who.get(s.approver_id)), approver_role=s.approver_role, second_approver=_ref(who.get(s.second_approver_id)), second_approver_role=s.second_approver_role,
            approval_stage=s.approval_stage, approved_at=s.approved_at, steps=counts.get(s.id, 0), next_due=next_due(Cadence(s, ch), today), last_run=last.get(s.id), rhythm_from_channel=bool(ch) and Cadence(s, ch).from_channel,
            can_edit=edit, can_submit=submit and counts.get(s.id, 0) > 0, can_approve=approve,
            channel_id=ch.id if ch else None, channel_target=target.label(ch.target_count, ch.target_per) if ch else None, channel_target_count=ch.target_count if ch else None,
            channel_target_per=ch.target_per if ch else None, target_can_edit=bool(ch) and target.may_set(actor, ch)))  # fmt: skip
    return out


def run_item(r: Run, piece_status: str | None = None, open_steps: int = 0) -> ContentRunItem:
    return ContentRunItem(id=r.id, period_start=r.period_start, theme=r.theme, notes=r.notes, references=r.references, piece_id=r.piece_id, piece_status=piece_status, open_steps=open_steps,
                          agent_state=r.agent_state, agent_message=r.agent_message, agent_piece_ids=[uuid.UUID(str(i)) for i in r.agent_piece_ids or []], created_at=r.created_at)  # fmt: skip


async def detail(session: AsyncSession, actor: Actor, seq: Sequence, today: date) -> ContentSequenceDetail:
    steps = await steps_of(session, seq.id)
    who = await people(session, *[i for st in steps for i in (st.user_id, st.approver_id)])
    runs = (await session.scalars(select(Run).where(Run.sequence_id == seq.id).order_by(Run.period_start.desc()).limit(30))).all()
    pieces = {p.id: p.status for p in (await session.scalars(select(Piece).where(Piece.id.in_([r.piece_id for r in runs if r.piece_id])))).all()} if runs else {}
    open_by_run = {}
    for r in runs:
        keys = [task_key(r.id, st.id) for st in steps]
        open_by_run[r.id] = (await session.scalar(select(func.count()).select_from(tasks).where(tasks.c.system_key.in_(keys), tasks.c.status == "open"))) or 0 if keys else 0
    base = (await items(session, actor, [seq], today))[0]
    return ContentSequenceDetail(
        **base.model_dump(),
        step_list=[StepOut(id=st.id, position=st.position, kind=st.kind, label=st.label, user_id=st.user_id, offset_days=st.offset_days, user=_ref(who.get(st.user_id)), approver=_ref(who.get(st.approver_id)), channel=st.channel, approver_id=st.approver_id, agent=st.agent) for st in steps],
        runs=[run_item(r, pieces.get(r.piece_id), open_by_run[r.id]) for r in runs],
    )  # fmt: skip


def need(allowed: bool, message: str) -> None:
    if not allowed:
        raise Forbidden(message)


def need_status(seq: Sequence, *statuses: str) -> None:
    if seq.status not in statuses:
        raise Conflict(f"That can't be done while the sequence is {seq.status.replace('_', ' ')}.")


async def check_people(session: AsyncSession, *ids: uuid.UUID | None) -> None:
    for i in {i for i in ids if i}:
        if await session.scalar(select(UserRecord.id).where(UserRecord.id == i, UserRecord.is_active.is_(True))) is None:
            raise NotFound("That person isn't an active teammate.")


async def check_channel(session: AsyncSession, program: str | None, channel: str | None) -> None:
    """A program is one an admin put on the Marketing programs list, and a channel is one of its channels (without a program: one of any program's). While nobody has set the list up
    yet there is nothing to check against, so any text is kept, as before."""
    from gtm.modules.tasks.marketing import ENTITY, FIELD
    from gtm.platform import picklists

    options = {o.value: o for o in await picklists.options(session, ENTITY, FIELD)}
    if not options:
        return
    if program and program not in options:
        raise Unprocessable("That program isn't on the list.")
    if channel:
        allowed = set(options[program].items or []) if program else {c for o in options.values() for c in (o.items or [])}
        if allowed and channel not in allowed:
            raise Unprocessable("That channel isn't one of the program's." if program else "That channel isn't on the list.")


def check_rhythm(rhythm: str, interval_days: int | None) -> None:
    if rhythm == "custom" and not interval_days:
        raise Unprocessable("A custom rhythm needs the number of days between periods.")


def reopen(seq: Sequence) -> None:
    """A change to an approved sequence puts it back to awaiting approval; nothing runs for it until it is approved again."""
    if seq.status == "approved":
        seq.status, seq.approved_at, seq.approved_by_id = "awaiting_approval", None, None
    seq.approval_stage = 0
    seq.updated_at = utc_now_naive()


async def close_pipeline_done(session: AsyncSession, run: Run, steps: list[Step], now: datetime) -> int:
    """S1: when the pipeline has done a step (the agent drafted, using the theme it was given), the person's open task for that step is closed, so the run moves on and never reads
    'Step 1, 2 days late' beside an approved piece. Only this run's own step tasks, only steps `next_action.pipeline_done` says are done. Returns how many were closed."""
    keys = [task_key(run.id, st.id) for st in steps if next_action.pipeline_done(st.kind, run)]
    if not keys:
        return 0
    closed = await session.execute(update(tasks).where(tasks.c.system_key.in_(keys), tasks.c.status == "open").values(status="completed", completed_at=now, updated_at=now))
    return closed.rowcount or 0


def period_is_new(cadence: Sequence | Cadence, last: date | None, period: date) -> bool:
    """S2: one run per period. A period is new only when it is past the newest existing run's own period (the run's date plus one step of the cadence), so changing the start date or the channel's
    target never makes a second run inside a period that already has one. A once cadence has one run ever."""
    if last is None:
        return True
    return period > last and period >= period_after(cadence, last, 1)
