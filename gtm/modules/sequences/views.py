"""What a sequence looks like from the outside: one prospect's timeline (done, now, next), the people in a sequence,
and how each step is doing."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import Integer, String, Text, column, func, or_, select, table
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.accounts import gone, segment
from gtm.modules.accounts.models import AccountRecord
from gtm.modules.outreach import fit_hold, waiting
from gtm.modules.outreach.linkedin_rules import CONNECTED_OR_LATER, NOT_ACCEPTED, WAITING_ACCEPT
from gtm.modules.outreach.models import ContactLinkedInLinkRecord, OutreachDraftRecord
from gtm.modules.outreach.pause_models import CampaignPauseRecord
from gtm.modules.outreach.vocabulary import LINKEDIN_CHANNELS
from gtm.modules.prospects.models import ProspectRecord
from gtm.modules.prospects.designation import clause as designation_clause
from gtm.modules.rep_tags.filters import person_tagged
from gtm.modules.mailboxes.models import connections
from gtm.modules.sequences import engine, event_merge, rules
from gtm.modules.sequences.engagement import engagement, manual_email
from gtm.modules.sequences.merge import render
from gtm.modules.sequences.models import EnrollmentRecord, RunRecord, SequenceRecord, StepRecord, VersionRecord
from gtm.modules.sequences.schemas import (
    EnrollmentView, LegacyDraft, PeopleCounts, PeoplePage, PersonRow, ProspectSequences, Results, RunView, StepResult,
)  # fmt: skip
from gtm.modules.sequences.service import get, summarize
from gtm.modules.sequences.vocabulary import ENROLLMENT_STATUSES, KINDS, MANUAL_TASK, OPEN_ENROLLMENT, OPEN_RUN, RUN_STATUSES, STOP_REASONS
from gtm.platform import workspace
from gtm.platform.auth import Actor
from gtm.platform.errors import NotFound
from gtm.platform.identity import UserRecord
from gtm.platform.schemas import PersonRef
from gtm.platform.types import utc_now_naive

_ai = table("outreach_sequences", column("id", UUID), column("contact_id", UUID), column("created_at"), column("subject_1", Text),
            column("email_1", Text), column("subject_2", Text), column("email_2", Text), column("subject_3", Text), column("email_3", Text))  # fmt: skip
_ai_steps = table("outreach_steps", column("sequence_id", UUID), column("step_number", Integer), column("subject", Text), column("body", Text),
                  column("status", String))  # fmt: skip

WAITING_ACCEPT_LABEL = "Waiting for acceptance"
QUEUED_BEHIND_LABEL = "After the earlier message"
NOT_ACCEPTED_LABEL = "Not accepted after 30 days"


async def _side_tasks(session: AsyncSession, enrollment_ids: list[uuid.UUID]) -> dict[tuple[uuid.UUID, uuid.UUID | None], Any]:
    """The task behind each step, by enrollment and step. Manual LinkedIn runs made before they kept their task's id are found this way too."""
    if not enrollment_ids:
        return {}
    t = engine.tasks.c
    rows = await session.execute(select(t.enrollment_id, t.step_id, t.id, t.status, t.completed_at).where(t.enrollment_id.in_(enrollment_ids), t.source == "cadence"))
    return {(row.enrollment_id, row.step_id): row for row in rows}


async def _waiting_on_them(session: AsyncSession, enrollments: list[EnrollmentRecord]) -> dict[uuid.UUID, bool]:
    """The open campaigns, and whether their person has accepted their sender. A message stored as waiting on an acceptance still is in any of them: until they accept, it waits for that; after, it waits behind the earlier message that came back."""
    running = [e for e in enrollments if e.status in OPEN_ENROLLMENT]
    if not running:
        return {}
    _l = ContactLinkedInLinkRecord
    links = await session.execute(select(_l.contact_id, _l.user_id).where(_l.contact_id.in_([e.contact_id for e in running]), _l.status.in_(CONNECTED_OR_LATER)))
    accepted = {(link.contact_id, link.user_id) for link in links}
    return {e.id: (e.contact_id, e.sender_id) in accepted for e in running}


def _as_seen(run: RunRecord, task: Any | None, waiting_on_them: dict[uuid.UUID, bool]) -> str:
    """Two kinds of step are stored as skipped so they don't hold up the emails after them, yet aren't finished. A manual LinkedIn step follows its task, and a message waits for the acceptance."""
    if run.outcome == WAITING_ACCEPT and run.enrollment_id in waiting_on_them:
        return "waiting"
    if run.outcome != MANUAL_TASK or task is None:
        return run.status
    return {"completed": "done", "dismissed": "skipped"}.get(task.status, "waiting")


def _run_view(run: RunRecord | None, step: StepRecord | None, number: int, values: dict[str, str], waiting_on_them: dict[uuid.UUID, bool], reviewed: bool = False, task: Any | None = None, written: dict[uuid.UUID, str] | None = None) -> RunView:
    kind = run.kind if run else step.kind if step else "task"
    status = _as_seen(run, task, waiting_on_them) if run else "planned"
    beside = bool(run and run.outcome == MANUAL_TASK and task is not None)
    # It has no date of its own: it comes back on the day they accept.
    on_them = bool(run and run.outcome == WAITING_ACCEPT and status == "waiting")
    queued = on_them and waiting_on_them.get(run.enrollment_id, False)
    ended_unanswered = bool(run and run.outcome == NOT_ACCEPTED)
    subject = body = None
    if kind == "email":
        if run and (run.body or run.subject):
            subject, body = run.subject, run.body
        elif step is not None:
            content = step.variant_b if run and run.variant == "B" and step.variant_b else {"subject": step.subject, "body": step.body}
            subject, body = render(content.get("subject"), values)[0] or None, render(content.get("body"), values)[0] or None
    elif step is not None:
        subject, body = render(step.title, values)[0] or None, render(step.notes, values)[0] or None
    # The note the writer made for this LinkedIn step, for the window to copy.
    if run and written and written.get(run.id):
        body = written[run.id]
    open_email = kind == "email" and status in ("scheduled", "waiting", "attention", "planned")
    return RunView(
        id=run.id if run else None, number=number, kind=kind, kind_label=KINDS.get(kind, kind), status=status,
        status_label=NOT_ACCEPTED_LABEL if ended_unanswered else QUEUED_BEHIND_LABEL if queued else WAITING_ACCEPT_LABEL if on_them else RUN_STATUSES.get(status, "Coming up"), summary=render(summarize(step, number == 1), values)[0] if step else KINDS.get(kind, kind),
        due_at=run.due_at if run and not on_them else None, done_at=(task.completed_at if beside else run.done_at) if run and not on_them else None, subject=subject, body=body, attention=run.attention if run else None,
        outcome=run.outcome if run else None, task_id=(task.id if beside else run.task_id) if run else None, can_edit=not reviewed and bool(run) and open_email,
        can_send=not reviewed and bool(run) and kind == "email" and status in ("waiting", "attention"),
        can_draft=not reviewed and bool(run) and open_email and bool(step and step.ai_instructions) and not (run and run.drafted_by_ai),
    )  # fmt: skip


async def enrollment_view(session: AsyncSession, enrollment: EnrollmentRecord) -> EnrollmentView:
    sequence = await session.get(SequenceRecord, enrollment.sequence_id)
    version = await session.get(VersionRecord, enrollment.version_id) if enrollment.version_id else None
    steps = await engine.steps_of(session, enrollment.version_id)
    runs = {r.step_number: r for r in (await session.scalars(select(RunRecord).where(RunRecord.enrollment_id == enrollment.id)
                                                             .order_by(RunRecord.created_at))).all()}  # fmt: skip
    contact, account, sender = await engine.person(session, enrollment)
    values = await event_merge.fill(session, enrollment, engine.merge_values(contact, account, sender)) if contact else {}
    numbers = sorted({*range(1, len(steps) + 1), *runs})
    open_ = enrollment.status in OPEN_ENROLLMENT
    reviewed = bool(sequence and sequence.reviewed)
    side = await _side_tasks(session, [enrollment.id])
    waiting_on_them = await _waiting_on_them(session, [enrollment])
    written = dict((await session.execute(select(OutreachDraftRecord.run_id, OutreachDraftRecord.body).where(OutreachDraftRecord.enrollment_id == enrollment.id, OutreachDraftRecord.channel.in_(LINKEDIN_CHANNELS), OutreachDraftRecord.body.is_not(None)))).tuples().all())
    views = [_run_view(runs.get(n), steps[n - 1] if n <= len(steps) else None, n, values, waiting_on_them, reviewed, side.get((enrollment.id, runs[n].step_id)) if n in runs else None, written) for n in numbers if n in runs or open_]
    if enrollment.status == "paused":
        # Nothing's due while it waits, whatever date a step still carries, and its tasks have gone.
        views = [view.model_copy(update={"status_label": "On hold", "due_at": None, "task_id": None}) if view.status in OPEN_RUN else view for view in views]
    # A step that won't send has no Skip on the prospect's page either (the no-Skip rule, 4 Nov; 5 Nov for finance titles and deleted accounts).
    if open_ and (note := fit_hold.current(await fit_hold.note_of(session, enrollment.id))):
        views = [view.model_copy(update={"held": note}) if view.status in (*OPEN_RUN, "attention", "planned") else view for view in views]
    return EnrollmentView(
        id=enrollment.id, sequence_id=enrollment.sequence_id, sequence_name=sequence.name if sequence else "Sequence", version=version.number if version else None,
        status=enrollment.status, status_label=ENROLLMENT_STATUSES.get(enrollment.status, enrollment.status), stop_reason=enrollment.stop_reason,
        stop_label=STOP_REASONS.get(enrollment.stop_reason or "") if enrollment.status in ("stopped", "removed", "completed") else None,
        paused_until=enrollment.paused_until, pause_reason=enrollment.pause_reason, reviewed=bool(sequence and sequence.reviewed),
        campaign_pause_id=await session.scalar(select(CampaignPauseRecord.id).where(CampaignPauseRecord.enrollment_id == enrollment.id, CampaignPauseRecord.resumed_at.is_(None)).limit(1)),
        sender=PersonRef(id=sender.id, name=sender.name) if sender else None, enrolled_at=enrollment.enrolled_at,
        sender_email=await session.scalar(select(connections.c.email_address).where(connections.c.user_id == sender.id, connections.c.is_active.is_(True)).order_by(connections.c.connected_at.asc().nulls_last()).limit(1)) if sender else None,
        sender_signature=await session.scalar(select(connections.c.signature).where(connections.c.user_id == sender.id, connections.c.is_active.is_(True)).order_by(connections.c.connected_at.asc().nulls_last()).limit(1)) if sender else None,
        replied_at=enrollment.replied_at, reply_tone=enrollment.reply_tone, runs=views,
    )  # fmt: skip


async def _legacy(session: AsyncSession, prospect_id: uuid.UUID) -> list[LegacyDraft]:
    row = (await session.execute(select(_ai).where(_ai.c.contact_id == prospect_id).order_by(_ai.c.created_at.desc()).limit(1))).first()
    if row is None:
        return []
    steps = (await session.execute(select(_ai_steps).where(_ai_steps.c.sequence_id == row.id).order_by(_ai_steps.c.step_number))).all()
    pairs = [(s.subject, s.body) for s in steps] or [(row.subject_1, row.email_1), (row.subject_2, row.email_2), (row.subject_3, row.email_3)]
    return [LegacyDraft(subject=subject, body=body) for subject, body in pairs if (body or "").strip()]


async def prospect(session: AsyncSession, actor: Actor, prospect_id: uuid.UUID) -> ProspectSequences:
    contact = await session.get(ProspectRecord, prospect_id)
    if contact is None:
        raise NotFound("No such prospect.")
    account = await session.get(AccountRecord, contact.company_id) if contact.company_id else None
    # Each workspace's page lists its own campaigns with them: the other's are held against them by the enrol check instead (A7, 14 Nov).
    rows = (await session.scalars(select(EnrollmentRecord).where(EnrollmentRecord.contact_id == prospect_id, workspace.mine(EnrollmentRecord.workspace, session)).order_by(EnrollmentRecord.enrolled_at.desc()))).all()
    # Two reps can each have them in a campaign (6 Nov 2026): the page leads with the viewer's own, and they can add their own while only someone else's is running.
    running = [e for e in rows if e.status in OPEN_ENROLLMENT]
    current = next((e for e in running if e.sender_id == actor.user_id), None) or next(iter(running), None)
    mine = any(e.sender_id == actor.user_id for e in running)
    reason = rules.contact_stop(contact)
    blocked = {"do_not_contact": "Marked do not contact.", "unsubscribed": "Opted out of email.", "bounced": "Their email bounced.",
               "meeting_booked": "A meeting is booked.", "not_interested": "Marked not interested.", "replied": "They replied."}.get(reason or "") or rules.never(contact, account)  # fmt: skip
    return ProspectSequences(
        current=await enrollment_view(session, current) if current else None,
        past=[await enrollment_view(session, e) for e in rows if e is not current][:10], blocked=blocked,
        can_enroll=not mine and (current is None or current.sender_id != actor.user_id) and blocked is None and not actor.impersonated_by and rules.may_enroll(actor.user_id, actor.is_admin, *await rules.owners_here(session, contact, account)),
        engagement=await engagement(session, contact), manual_email=manual_email(contact.enrichment_data),
        earlier_ai_drafts=await _legacy(session, prospect_id),
    )  # fmt: skip


def whose(actor: Actor, *, mine: bool = False, ae: list[uuid.UUID] | None = None, sdr: list[uuid.UUID] | None = None, rep: list[uuid.UUID] | None = None,
          designation: list[str] | None = None, designation_contains: str | None = None, tag: list[uuid.UUID] | None = None) -> list[Any]:
    """A campaign's people narrowed to someone's (4 Nov 2026): mine (I'm their AE, SDR or sender), or by AE, SDR or the rep sending; or by job title (14 Nov 2026)."""
    p, e = ProspectRecord, EnrollmentRecord
    title = designation_clause(p.title, designation or (), designation_contains)
    return [
        *((title,) if title is not None else ()),
        *((person_tagged(actor.user_id, tag, p.id, p.company_id),) if tag else ()),
        *((or_(p.assigned_to_id == actor.user_id, p.sdr_id == actor.user_id, e.sender_id == actor.user_id),) if mine else ()),
        *((p.assigned_to_id.in_(ae),) if ae else ()), *((p.sdr_id.in_(sdr),) if sdr else ()), *((e.sender_id.in_(rep),) if rep else ()),
    ]


async def people(session: AsyncSession, actor: Actor, sequence_id: uuid.UUID, status: str | None, q: str | None, who: list[Any] | None = None, missing: str | None = None,
                 limit: int = 100, offset: int = 0) -> PeoplePage:  # fmt: skip
    sequence = await get(session, actor, sequence_id)
    base = select(EnrollmentRecord, ProspectRecord, AccountRecord).join(ProspectRecord, ProspectRecord.id == EnrollmentRecord.contact_id) \
        .outerjoin(AccountRecord, AccountRecord.id == ProspectRecord.company_id).where(EnrollmentRecord.sequence_id == sequence.id, gone.not_gone(EnrollmentRecord.contact_id), *(who or ()))  # fmt: skip
    if status:
        base = base.where(EnrollmentRecord.status == status)
    if missing in ("phone", "linkedin"):  # the People tab's "missing a phone / LinkedIn" strip: the same blank rule as its counts
        from gtm.modules.prospect_runs.re_enrich import lacking

        base = base.where(lacking(missing), EnrollmentRecord.status.in_(OPEN_ENROLLMENT))
    if q and q.strip():
        like = f"%{q.strip()}%"
        base = base.where(or_(ProspectRecord.first_name.ilike(like), ProspectRecord.last_name.ilike(like), ProspectRecord.email.ilike(like), AccountRecord.name.ilike(like)))
    # One page at a time, newest first; the status, search, whose and missing-data choices all apply to everyone in the campaign, and the total is theirs.
    total = int(await session.scalar(base.with_only_columns(func.count(EnrollmentRecord.id)).order_by(None)) or 0)
    rows = (await session.execute(base.order_by(EnrollmentRecord.enrolled_at.desc(), EnrollmentRecord.id).limit(limit).offset(offset))).all()
    ids = [e.id for e, _c, _a in rows]
    upcoming: dict[uuid.UUID, Any] = {}
    if ids:
        for run in (await session.scalars(select(RunRecord).where(RunRecord.enrollment_id.in_(ids), RunRecord.status.in_(OPEN_RUN)))).all():
            upcoming.setdefault(run.enrollment_id, run)
    totals = dict((await session.execute(select(StepRecord.version_id, func.count()).where(
        StepRecord.version_id.in_({e.version_id for e, _c, _a in rows if e.version_id})).group_by(StepRecord.version_id))).all()) if rows else {}  # fmt: skip
    senders = dict((await session.execute(select(UserRecord.id, UserRecord.name).where(UserRecord.id.in_({e.sender_id for e, _c, _a in rows if e.sender_id})))).all()) if rows else {}
    # Why each person on this page who hasn't started hasn't, when it isn't room: the same rule as Review & send, for the page's queued rows only.
    why = await waiting.reasons(session, utc_now_naive(), [(e.id, a.name if a else None, c.company_id, sequence.status, sequence.name, e.start_after, e.start_reason, e.enrolled_at, e.enrolled_by) for e, c, a in rows if e.status == "queued"], actor.user_id)
    counts = PeopleCounts(**{k: v for k, v in (await _tally(session, sequence.id, who)).items() if k in PeopleCounts.model_fields})
    moves = await _moves(session, [e for e, _c, _a in rows])
    items = []
    for enrollment, contact, account in rows:
        nxt = upcoming.get(enrollment.id)
        items.append(PersonRow(
            enrollment_id=enrollment.id, prospect=PersonRef(id=contact.id, name=" ".join(p for p in (contact.first_name, contact.last_name) if p) or contact.email or "Prospect"),
            title=contact.title, account=account.name if account else None, status=enrollment.status, status_label=ENROLLMENT_STATUSES.get(enrollment.status, enrollment.status),
            waiting_note=why.get(enrollment.id), step=enrollment.current_step, total=totals.get(enrollment.version_id, 0), next_label=f"{KINDS.get(nxt.kind, nxt.kind)} · {RUN_STATUSES.get(nxt.status, '')}" if nxt else None,
            next_at=nxt.due_at if nxt else None, sender=PersonRef(id=enrollment.sender_id, name=senders.get(enrollment.sender_id, "Former teammate")) if enrollment.sender_id else None,
            stop_label=STOP_REASONS.get(enrollment.stop_reason or "") if enrollment.status not in OPEN_ENROLLMENT else None, moved_note=moves.get(enrollment.id),
            replied_at=enrollment.replied_at, reply_tone=enrollment.reply_tone, enrolled_at=enrollment.enrolled_at,
        ))  # fmt: skip
    return PeoplePage(items=items, counts=counts, total=total)


async def _moves(session: AsyncSession, enrollments: list[EnrollmentRecord]) -> dict[uuid.UUID, str]:
    """For the people on this page who were moved between sequences (sequences.bulk): where from, or where to."""
    if not enrollments:
        return {}
    e, s = EnrollmentRecord, SequenceRecord
    came = {row.id: row.moved_from_enrollment_id for row in enrollments if row.moved_from_enrollment_id}
    names = dict((await session.execute(select(e.id, s.name).join(s, s.id == e.sequence_id).where(e.id.in_(set(came.values()))))).all()) if came else {}
    out = {new: f"Moved from {names[old]}" for new, old in came.items() if old in names}
    went = (await session.execute(select(e.moved_from_enrollment_id, s.name).join(s, s.id == e.sequence_id).where(e.moved_from_enrollment_id.in_([row.id for row in enrollments])))).all()
    return {**out, **{old: f"Moved to {name}" for old, name in went}}


async def _tally(session: AsyncSession, sequence_id: uuid.UUID, who: list[Any] | None = None) -> dict[str, int]:
    query = select(EnrollmentRecord.status, func.count()).where(EnrollmentRecord.sequence_id == sequence_id, gone.not_gone(EnrollmentRecord.contact_id))
    if who:
        query = query.join(ProspectRecord, ProspectRecord.id == EnrollmentRecord.contact_id).where(*who)
    return dict((await session.execute(query.group_by(EnrollmentRecord.status))).all())


def scoped(sequence_id: uuid.UUID, abm_tiers: tuple[str, ...] = (), segments: tuple[str, ...] = ()) -> list[Any]:
    """The people of a campaign the Results tab is looking at: everyone, or those whose account is in the tier and segment asked for."""
    scope = [c for c in (segment.one_of(AccountRecord.abm_tier, abm_tiers), segment.one_of(AccountRecord.motion, segments)) if c is not None]
    where = [EnrollmentRecord.sequence_id == sequence_id]
    if scope:
        where.append(EnrollmentRecord.contact_id.in_(select(ProspectRecord.id).join(AccountRecord, AccountRecord.id == ProspectRecord.company_id).where(*scope)))
    return where


@dataclass
class Seen:
    """Every step run of a campaign as the Results tab reads it. Its counts and the names behind each count are both taken from here, so they can't differ."""

    enrollments: list[EnrollmentRecord]
    runs: list[tuple[RunRecord, str | None]]
    state: dict[uuid.UUID, str]
    last_done: dict[uuid.UUID, int]
    reasons: dict[uuid.UUID, str | None]

    def hits(self, run: RunRecord) -> set[str]:
        """Which of a step's numbers this run counts in."""
        seen, n = self.state[run.id], run.step_number
        ended_here = self.last_done.get(run.enrollment_id) == n
        return {"reached"} | {key for key, yes in (
            ("done", seen in ("sent", "done")), ("waiting", seen in OPEN_RUN), ("skipped", seen == "skipped"), ("bounced", run.status == "bounced"),
            ("replies", self.reasons.get(run.enrollment_id) == "replied" and ended_here), ("meetings", self.reasons.get(run.enrollment_id) == "meeting_booked" and ended_here),
        ) if yes}  # fmt: skip

    def to_come(self, number: int) -> list[EnrollmentRecord]:
        """Who is still in the campaign and hasn't got to this step yet: what is left of it."""
        there = {run.enrollment_id for run, _mode in self.runs if run.step_number == number}
        return [e for e in self.enrollments if e.status in OPEN_ENROLLMENT and e.id not in there and (e.current_step or 0) < number]


async def seen_runs(session: AsyncSession, where: list[Any]) -> Seen:
    enrollments = list((await session.scalars(select(EnrollmentRecord).where(*where))).all())
    runs = [(run, mode) for run, mode in (await session.execute(select(RunRecord, StepRecord.email_mode).outerjoin(StepRecord, StepRecord.id == RunRecord.step_id)
                                                                  .join(EnrollmentRecord, EnrollmentRecord.id == RunRecord.enrollment_id).where(*where))).all()]  # fmt: skip
    side = await _side_tasks(session, [e.id for e in enrollments])
    waiting_on_them = await _waiting_on_them(session, enrollments)
    state = {run.id: _as_seen(run, side.get((run.enrollment_id, run.step_id)), waiting_on_them) for run, _mode in runs}
    last_done: dict[uuid.UUID, int] = {}
    for run, _mode in runs:
        if state[run.id] in ("sent", "done"):
            last_done[run.enrollment_id] = max(last_done.get(run.enrollment_id, 0), run.step_number)
    return Seen(enrollments, runs, state, last_done, {e.id: e.stop_reason for e in enrollments})


async def results(session: AsyncSession, actor: Actor, sequence_id: uuid.UUID, abm_tiers: tuple[str, ...] = (), segments: tuple[str, ...] = ()) -> Results:
    sequence = await get(session, actor, sequence_id)
    read = await seen_runs(session, scoped(sequence.id, abm_tiers, segments))
    enrollments, runs, seen = read.enrollments, read.runs, read.state
    live_steps = await engine.steps_of(session, sequence.current_version_id)
    by_step: dict[int, StepResult] = {}

    def row(n: int, kind: str) -> StepResult:
        return by_step.setdefault(n, StepResult(number=n, kind=kind, summary=summarize(live_steps[n - 1], n == 1) if n <= len(live_steps) else KINDS.get(kind, kind),
                                                reached=0, done=0, waiting=0, skipped=0, replies=0, meetings=0, bounced=0, variants={}))  # fmt: skip

    for run, _mode in runs:
        item = row(run.step_number, run.kind)
        hits = read.hits(run)
        for key in hits:
            setattr(item, key, getattr(item, key) + 1)
        if run.variant and run.status in ("sent", "bounced"):
            stats = item.variants.setdefault(run.variant, {"sent": 0, "replies": 0})
            stats["sent"] += 1
            stats["replies"] += "replies" in hits
    # What is left (R3.4a, 20 Nov 2026): a step nobody has reached yet is listed too once people are in the campaign, with how many are still to come to it.
    if enrollments:
        for n, step in enumerate(live_steps, start=1):
            row(n, step.kind).to_come = len(read.to_come(n))
    counted = [e.status for e in enrollments]
    automatic = sum(1 for r, mode in runs if r.status == "sent" and r.kind == "email" and mode != "review")
    manual = sum(1 for r, mode in runs if (seen[r.id] == "done" and r.kind != "email") or (r.status == "sent" and mode == "review"))
    return Results(
        enrolled=len(enrollments), people=PeopleCounts(**{s: counted.count(s) for s in PeopleCounts.model_fields}),
        replied=sum(1 for e in enrollments if e.stop_reason == "replied" or e.replied_at), positive=sum(1 for e in enrollments if e.reply_tone == "positive"),
        meetings=sum(1 for e in enrollments if e.stop_reason == "meeting_booked"), bounced=sum(1 for e in enrollments if e.stop_reason == "bounced"),
        opted_out=sum(1 for e in enrollments if e.stop_reason == "unsubscribed"), automatic_touches=automatic, manual_touches=manual,
        steps=[by_step[n] for n in sorted(by_step)],
    )  # fmt: skip
