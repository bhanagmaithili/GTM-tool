"""How it's going with one person, and what's waiting on the rep (spec 37). Pure: campaign.py hands it what it read."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from gtm.modules.sequences.vocabulary import MANUAL_TASK, OPEN_ENROLLMENT, OPEN_RUN
from gtm.modules.timeline.touches import ACCEPTED_LABEL, BOUNCED_LABEL, MEETING, NEGATIVE, PLANNED, POSITIVE, SENT, Touch

LATE, ON_TIME, NOT_STARTED, REPLIED, BOUNCED, PAUSED, FINISHED, NONE = "late", "on_time", "not_started", "replied", "bounced", "paused", "finished", "none"
DO_NOT_CONTACT, OPTED_OUT, ACCOUNT_INACTIVE = "do_not_contact", "opted_out", "account_inactive"
# What a person's own record says, when it means no more outreach (rules.contact_stop). Answers are read from their touches first.
_STOP_STATES = {"meeting_booked": MEETING, "not_interested": NEGATIVE, "replied": REPLIED}
STEP, RESPONSE = "step", "response"
TASK_OVER = ("completed", "dismissed")
# Ways an email or task asks for the rep. A scheduled email goes by itself, so it only asks once it's late.
_ASKS_THE_REP = ("waiting", "attention")


@dataclass
class PaceStep:
    run_id: uuid.UUID
    kind: str
    number: int
    of: int | None
    name: str | None
    due_at: datetime | None
    draft_id: uuid.UUID | None
    sender_id: uuid.UUID | None


@dataclass
class Pace:
    state: str
    late_days: int | None = None
    step: PaceStep | None = None
    act: str | None = None
    also: PaceStep | None = None


def late_before(now: datetime) -> datetime:
    """A step is late once it's more than a working day past due: due before the start of the last working day."""
    day = now.date() - timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return datetime(day.year, day.month, day.day)


def working_days_since(then: datetime, now: datetime) -> int:
    days = (now.date() - then.date()).days
    return sum((then.date() + timedelta(days=offset)).weekday() < 5 for offset in range(1, days + 1))


def _still_to_do(run: Any, task: Any | None) -> bool:
    if run.outcome == MANUAL_TASK:
        return task is not None and task.status not in TASK_OVER
    return run.status in OPEN_RUN


def _is_done(run: Any, task: Any | None) -> bool:
    if run.outcome == MANUAL_TASK:
        return task is not None and task.status == "completed"
    return run.status in ("sent", "done")


def _latest_answer(touches: list[Touch], enrollment: Any | None) -> Touch | None:
    """The answer the rep should know about. In a running campaign only one since it began counts, and an acceptance isn't an answer: the campaign just carries on."""
    since = enrollment.enrolled_at if enrollment is not None and enrollment.status in OPEN_ENROLLMENT else None
    for touch in reversed(touches):
        if touch.state == PLANNED or touch.reply_label == ACCEPTED_LABEL:
            continue
        if (touch.state != SENT or touch.reply_label) and (since is None or (touch.at is not None and touch.at >= since)):
            return touch
    return None


def _answer_state(touch: Touch) -> str:
    if touch.reply_label == BOUNCED_LABEL:
        return BOUNCED
    return touch.state if touch.state in (POSITIVE, NEGATIVE, MEETING) else REPLIED


def read(touches: list[Touch], enrollment: Any | None, steps: list[Any], runs: list[Any], tasks: dict[Any, Any], drafts: dict[uuid.UUID, uuid.UUID], summary_of: Any, now: datetime, *, stop: str | None = None, account_active: bool = True) -> Pace:
    """``stop`` is rules.contact_stop for them. Whatever a campaign still has open, nobody's sent to reach someone it says not to."""
    if stop == "do_not_contact":
        return Pace(state=DO_NOT_CONTACT)
    if stop == "unsubscribed":
        return Pace(state=OPTED_OUT)
    if not account_active:
        return Pace(state=ACCOUNT_INACTIVE)
    answer = _latest_answer(touches, enrollment)
    if answer is not None:
        state = _answer_state(answer)
        return Pace(state=state, act=RESPONSE if state in (POSITIVE, NEGATIVE, REPLIED) else None)
    if stop in _STOP_STATES:
        state = _STOP_STATES[stop]
        return Pace(state=state, act=RESPONSE if state in (NEGATIVE, REPLIED) else None)
    if enrollment is None or enrollment.status == "removed":
        return Pace(state=NONE)
    if enrollment.status not in OPEN_ENROLLMENT:
        return Pace(state=FINISHED)
    if enrollment.status == "paused":
        return Pace(state=PAUSED)
    task_of = lambda run: tasks.get((enrollment.id, run.step_id))  # noqa: E731
    waiting = sorted((run for run in runs if _still_to_do(run, task_of(run))), key=lambda run: (run.due_at is None, run.due_at or now))
    first = waiting[0] if waiting else None
    def step_of(run: Any) -> PaceStep:
        number = run.step_number
        known = steps[number - 1] if number <= len(steps) else None
        return PaceStep(run.id, run.kind, number, len(steps) or None, summary_of(known, number == 1) if known else None, run.due_at, drafts.get(run.id), enrollment.sender_id)
    def asks_now(run: Any) -> bool:
        return run.due_at is not None and run.due_at <= now and (run.status in _ASKS_THE_REP or run.outcome == MANUAL_TASK)
    step = step_of(first) if first is not None else None
    # A manual LinkedIn step sits beside the campaign, so what the campaign is waiting on can be due alongside it.
    second = next((run for run in waiting[1:] if asks_now(run)), None)
    also = step_of(second) if second is not None else None
    if first is not None and first.due_at is not None and first.due_at < late_before(now):
        return Pace(state=LATE, late_days=working_days_since(first.due_at, now), step=step, act=STEP, also=also)
    due = first is not None and asks_now(first)
    started = any(_is_done(run, task_of(run)) for run in runs)
    return Pace(state=ON_TIME if started else NOT_STARTED, step=step, act=STEP if due else None, also=also if due else None)
