"""How it's going with one person, and what's waiting on the rep (spec 37). Pure: campaign.py hands it what it read."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from gtm.modules.sequences.vocabulary import MANUAL_TASK, OPEN_ENROLLMENT, OPEN_RUN
from gtm.modules.timeline.touches import ACCEPTED_LABEL, BOUNCED_LABEL, MEETING, NEGATIVE, PLANNED, POSITIVE, SENT, Touch

LATE, ON_TIME, NOT_STARTED, REPLIED, BOUNCED, PAUSED, FINISHED, NONE = "late", "on_time", "not_started", "replied", "bounced", "paused", "finished", "none"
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


def read(touches: list[Touch], enrollment: Any | None, steps: list[Any], runs: list[Any], tasks: dict[Any, Any], drafts: dict[uuid.UUID, uuid.UUID], summary_of: Any, now: datetime) -> Pace:
    answer = _latest_answer(touches, enrollment)
    if answer is not None:
        state = _answer_state(answer)
        return Pace(state=state, act=RESPONSE if state in (POSITIVE, NEGATIVE, REPLIED) else None)
    if enrollment is None or enrollment.status == "removed":
        return Pace(state=NONE)
    if enrollment.status not in OPEN_ENROLLMENT:
        return Pace(state=FINISHED)
    if enrollment.status == "paused":
        return Pace(state=PAUSED)
    task_of = lambda run: tasks.get((enrollment.id, run.step_id))  # noqa: E731
    waiting = sorted((run for run in runs if _still_to_do(run, task_of(run))), key=lambda run: (run.due_at is None, run.due_at or now))
    first = waiting[0] if waiting else None
    step = None
    if first is not None:
        number = first.step_number
        known = steps[number - 1] if number <= len(steps) else None
        step = PaceStep(first.id, first.kind, number, len(steps) or None, summary_of(known, number == 1) if known else None, first.due_at, drafts.get(first.id), enrollment.sender_id)
    if first is not None and first.due_at is not None and first.due_at < late_before(now):
        return Pace(state=LATE, late_days=working_days_since(first.due_at, now), step=step, act=STEP)
    due = first is not None and first.due_at is not None and first.due_at <= now and (first.status in _ASKS_THE_REP or first.outcome == MANUAL_TASK)
    started = any(_is_done(run, task_of(run)) for run in runs)
    return Pace(state=ON_TIME if started else NOT_STARTED, step=step, act=STEP if due else None)
