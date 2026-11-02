"""One person's campaign as a row of touches, oldest first (spec 37). Pure: campaign.py reads what it needs and hands it here.

A touch is something we did: an email, a call, a LinkedIn message, or a meeting. A reply, an acceptance or a bounce isn't a touch of its own: it
colours the touch it answers, and earlier touches keep their colour. Colours come from what's already stored, never from reading a reply again:
the outcome the Reply Agent's result stored, the older sheet and Instantly marks, and a call's disposition.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from gtm.modules.outreach.linkedin_rules import WAITING_ACCEPT
from gtm.modules.outreach.vocabulary import REPLY_CATEGORIES, TOUCH_OUTCOMES
from gtm.modules.sequences.vocabulary import ENROLLMENT_STATUSES, MANUAL_TASK, OPEN_ENROLLMENT, OPEN_RUN, STOP_REASONS
from gtm.platform.domains import is_ours

PLANNED, SENT, POSITIVE, NEGATIVE, MEETING = "planned", "sent", "positive", "negative", "meeting"
# The most touches a row carries. One contact has nearly a thousand logged; the row says how many came before.
MOST_TOUCHES = 40
# Instantly's webhook and M4's history both logged the same email, seconds apart.
_SAME_SEND = timedelta(minutes=10)
_NEAR_TASK = timedelta(minutes=10)

_REPLY_CLASSES = {"replied_positive": POSITIVE, "replied_negative": NEGATIVE, "opted_out": NEGATIVE, "bounced": NEGATIVE}
_INSTANTLY_MARKS = {"interest": POSITIVE, "lead_interested": POSITIVE, "lead_not_interested": NEGATIVE, "lead_meeting_booked": MEETING}
# A wrong number or no answer isn't their answer, so those stay yellow.
_CALL_OUTCOMES = {
    "interested_follow_up_required": POSITIVE, "referral": POSITIVE, "redirected_other_icp": POSITIVE, "demo_scheduled_booked": MEETING, "meeting_confirmed": MEETING,
    "connected_not_interested": NEGATIVE, "do_not_contact_dnc": NEGATIVE, "contact_poor_fit": NEGATIVE,
}  # fmt: skip
_SENT_EVENTS = frozenset({"sent", "email_sent", "manual_email_logged"})
_NOT_A_TOUCH = frozenset({"opened", "email_opened", "link_clicked", "email_link_clicked"})
_BOUNCES = frozenset({"bounced", "email_bounced"})
_ANSWERS = frozenset({"replied", "reply_received", "interest", "lead_interested", "lead_not_interested", "lead_out_of_office", "lead_meeting_booked"})
# What the older LinkedIn log wrote, in its own fixed words.
_LINKEDIN_ANSWERS = (("linkedin connect accepted", POSITIVE), ("meeting rejected", NEGATIVE), ("meeting booked", MEETING))
_STATUS_OUTCOMES = {"interested": POSITIVE, "not_interested": NEGATIVE, "wrong_person": NEGATIVE, "meeting_booked": MEETING, "bounced": NEGATIVE}
_HISTORY_STATUSES = frozenset({"sent", "replied", *_STATUS_OUTCOMES})
ACCEPTED_LINK = frozenset({"connected", "messaged", "replied"})
ACCEPTED_LABEL, BOUNCED_LABEL = "Accepted on LinkedIn", "Bounced"
_ACCEPTED_LOGGED = frozenset({"accepted", "follow_up"})
_LOGGED_OUTCOMES = {"meeting_booked": MEETING, "meeting_rejected": NEGATIVE}
_STOPPED_FOR_GOOD = frozenset({"unsubscribed", "do_not_contact", "not_interested", "bounced"})
_STOP_OUTCOMES = {"meeting_booked": MEETING, **dict.fromkeys(_STOPPED_FOR_GOOD, NEGATIVE)}
_ADDRESS = re.compile(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+")


@dataclass
class Touch:
    channel: str
    at: datetime | None
    state: str = SENT
    by_id: uuid.UUID | None = None
    by: str | None = None
    step_name: str | None = None
    first_line: str | None = None
    reply_label: str | None = None
    reply_summary: str | None = None
    activity_id: uuid.UUID | None = None
    instantly: bool = False


@dataclass
class Current:
    label: str
    step: int | None = None
    of: int | None = None
    next_label: str | None = None
    next_at: datetime | None = None


@dataclass
class PersonRow:
    touches: list[Touch] = field(default_factory=list)
    earlier: int = 0
    current: Current | None = None
    pace: Any = None


def _meta(row: Any, key: str) -> Any:
    meta = row.metadata if isinstance(row.metadata, dict) else {}
    return meta.get(key)


def _first_line(row: Any) -> str | None:
    if row.email_subject and row.email_subject != "(no subject)":
        return row.email_subject
    line = next((part.strip() for part in (row.content or "").splitlines() if part.strip()), None)
    return line[:140] if line else None


def _outcome_of_answer(row: Any) -> str | None:
    """What a reply meant: what was stored at the time, then the older marks."""
    stored = _meta(row, "touch_outcome")
    if stored in (POSITIVE, NEGATIVE, MEETING):
        return stored
    if _meta(row, "reply_category"):
        return TOUCH_OUTCOMES.get(_meta(row, "reply_category"))
    reply_class = _meta(row, "reply_class")
    if reply_class in _REPLY_CLASSES:
        return _REPLY_CLASSES[reply_class]
    return _INSTANTLY_MARKS.get(_meta(row, "event") or _meta(row, "event_type") or "")


def _is_from_them(row: Any, email: str | None) -> bool:
    found = _ADDRESS.search(row.email_from or "")
    return bool(found and email and found.group(0).lower() == email.lower())


def _read_email(row: Any, email: str | None) -> str | None:
    """touch, answer, bounce, or None for what isn't either (an open, a click, mail between other people)."""
    event = _meta(row, "event") or _meta(row, "event_type")
    if event in _NOT_A_TOUCH:
        return None
    if event in _BOUNCES:
        return "bounce"
    if event in _ANSWERS:
        return "answer"
    if event in _SENT_EVENTS or row.source in ("campaign", "deal_cycle"):
        return "touch"
    if row.source not in ("personal_email_sync", "gmail_sync"):
        return None
    sender = _ADDRESS.search(row.email_from or "")
    if sender and is_ours(sender.group(0)):
        return "touch"
    return "answer" if _is_from_them(row, email) else None


def _last_of(touches: list[Touch], channel: str | None = None) -> Touch | None:
    return next((touch for touch in reversed(touches) if channel is None or touch.channel == channel), None)


def _answer(touches: list[Touch], outcome: str | None, row: Any, channel: str | None = None) -> None:
    """Their answer colours the touch it answers. A later answer on the same touch wins, so the row shows where it landed."""
    touch = _last_of(touches, channel) or _last_of(touches)
    if touch is None:
        return
    if outcome:
        touch.state = outcome
    category = _meta(row, "reply_category")
    if category:
        touch.reply_label = REPLY_CATEGORIES.get(category)
    elif outcome:
        touch.reply_label = {POSITIVE: "Positive reply", NEGATIVE: "Not interested", MEETING: "Meeting booked"}[outcome]
    else:
        touch.reply_label = touch.reply_label or "Replied"
    touch.reply_summary = _meta(row, "reply_summary") or touch.reply_summary


def _from_activities(activities: list[Any], email: str | None, names: dict[uuid.UUID, str]) -> list[Touch]:
    touches: list[Touch] = []
    for row in sorted(activities, key=lambda item: item.created_at):
        by = names.get(row.created_by_id) if row.created_by_id else None
        made = Touch(channel=row.type, at=row.created_at, by_id=row.created_by_id, by=by, first_line=_first_line(row), activity_id=row.id)
        if row.type == "email":
            read = _read_email(row, email)
            if read == "bounce":
                _answer(touches, NEGATIVE, row, "email")
                if (touch := _last_of(touches, "email")) is not None:
                    touch.reply_label = BOUNCED_LABEL
            elif read == "answer":
                _answer(touches, _outcome_of_answer(row), row)
            elif read == "touch":
                made.instantly = row.source == "instantly"
                made.by = by or ("Instantly" if made.instantly else None)
                previous = _last_of(touches, "email")
                # The same email logged twice: keep the one that has its subject.
                if made.instantly and previous and previous.instantly and previous.at and row.created_at - previous.at < _SAME_SEND:
                    previous.first_line = previous.first_line or made.first_line
                else:
                    touches.append(made)
        elif row.type == "call":
            made.state = _CALL_OUTCOMES.get(_meta(row, "call_disposition") or "", SENT)
            if made.state != SENT:
                made.reply_label = str(_meta(row, "call_disposition")).replace("_", " ").capitalize()
            touches.append(made)
        elif row.type == "linkedin":
            words = (row.content or "").strip().lower()
            answer = next((outcome for prefix, outcome in _LINKEDIN_ANSWERS if words.startswith(prefix)), None)
            if answer:
                if touches and _last_of(touches, "linkedin"):
                    _answer(touches, answer, row, "linkedin")
                else:
                    made.state = answer
                    touches.append(made)
            elif _meta(row, "event") == "reply_received":
                _answer(touches, _outcome_of_answer(row), row, "linkedin")
            else:
                touches.append(made)
        elif row.type == "meeting":
            made.state = MEETING
            touches.append(made)
    return touches


def _apply_linkedin(touches: list[Touch], contact: Any, link: Any | None) -> None:
    """An acceptance isn't logged as a touch, since it's their move: it's on the rep's link. Older HeyReach status counts too, with its date where known."""
    logged = (contact.linkedin_status or "").lower()
    accepted = bool(link and link.status in ACCEPTED_LINK) or logged in _ACCEPTED_LOGGED
    linkedin = [touch for touch in touches if touch.channel == "linkedin"]
    if not linkedin and (accepted or logged in ("sent", "inmail", *_LOGGED_OUTCOMES)):
        touches.append(Touch(channel="linkedin", at=(link.connected_at if link else None) or contact.linkedin_last_at, first_line="LinkedIn, from before go-live"))
        touches.sort(key=lambda touch: touch.at or datetime.min)
        linkedin = [touch for touch in touches if touch.channel == "linkedin"]
    if accepted and linkedin and linkedin[0].state == SENT:
        linkedin[0].state, linkedin[0].reply_label = POSITIVE, ACCEPTED_LABEL
    if logged in _LOGGED_OUTCOMES and linkedin and linkedin[-1].state == SENT:
        linkedin[-1].state, linkedin[-1].reply_label = _LOGGED_OUTCOMES[logged], logged.replace("_", " ").capitalize()


def _apply_contact_marks(touches: list[Touch], contact: Any) -> None:
    """Older marks from Instantly and the sheets, for someone whose touches say nothing about how they answered."""
    status = (contact.sequence_status or "").lower()
    if status in _HISTORY_STATUSES and not any(touch.state != PLANNED for touch in touches):
        touches.insert(0, Touch(channel="email", at=contact.last_touched_at, first_line="Email, from before go-live", by="Instantly"))
    done = [touch for touch in touches if touch.state != PLANNED]
    last = _last_of(done)
    if last is None or any(touch.state != SENT for touch in done):
        return
    history = _REPLY_CLASSES.get((contact.history_outcome or "").lower())
    outcome = _STATUS_OUTCOMES.get(status) or history
    if outcome:
        last.state, last.reply_label = outcome, {POSITIVE: "Positive reply", NEGATIVE: "Not interested", MEETING: "Meeting booked"}[outcome]


def _apply_campaign(touches: list[Touch], enrollment: Any, steps: list[Any], runs: list[Any], tasks: dict[Any, Any], summary_of: Any, link: Any | None = None) -> Current:
    """Where a campaign's steps add to what's already logged: the step's name on what it sent, and what's still to come. Manual LinkedIn steps follow their task, and a message waiting for an acceptance is still to come until they accept."""
    by_activity = {touch.activity_id: touch for touch in touches if touch.activity_id}
    by_number = {run.step_number: run for run in runs}
    names = {index + 1: summary_of(step, index == 0) for index, step in enumerate(steps)}
    open_ = enrollment.status in OPEN_ENROLLMENT
    coming: list[Touch] = []
    for number in sorted({*names, *by_number}):
        run = by_number.get(number)
        step = steps[number - 1] if number <= len(steps) else None
        channel = run.kind if run else step.kind if step else "email"
        channel = channel if channel in ("email", "linkedin", "call") else "email"
        name = names.get(number)
        task = tasks.get((enrollment.id, run.step_id)) if run else None
        side = bool(run and run.outcome == MANUAL_TASK)
        if run and run.activity_id in by_activity:
            by_activity[run.activity_id].step_name = name
        elif side and task is not None and task.status == "completed":
            # The task's own logged touch is the circle. It only gets one here if none was logged.
            near = next((touch for touch in touches if touch.channel == channel and touch.at and task.completed_at and abs(touch.at - task.completed_at) < _NEAR_TASK), None)
            if near is not None:
                near.step_name = name
            else:
                touches.append(Touch(channel=channel, at=task.completed_at, step_name=name))
        elif side and (task is None or task.status == "open"):
            coming.append(Touch(channel=channel, at=run.due_at, state=PLANNED, step_name=name))
        elif run and run.outcome == WAITING_ACCEPT and open_ and not (link and link.status in ACCEPTED_LINK):
            coming.append(Touch(channel=channel, at=None, state=PLANNED, step_name=name))
        elif run and run.status == "bounced":
            touches.append(Touch(channel=channel, at=run.done_at, state=NEGATIVE, step_name=name, reply_label=BOUNCED_LABEL))
        elif run and run.status in ("sent", "done"):
            touches.append(Touch(channel=channel, at=run.done_at, step_name=name))
        elif run and run.status in OPEN_RUN:
            coming.append(Touch(channel=channel, at=run.due_at, state=PLANNED, step_name=name))
        elif run is None and open_:
            coming.append(Touch(channel=channel, at=None, state=PLANNED, step_name=name))
        elif run is None and enrollment.stop_reason in _STOPPED_FOR_GOOD:
            coming.append(Touch(channel=channel, at=None, state=PLANNED, step_name=name, reply_label="Won't be sent"))
    touches.sort(key=lambda touch: touch.at or datetime.min)
    touches.extend(coming)
    done = [touch for touch in touches if touch.state != PLANNED]
    # The campaign ended on an answer, so the last touch takes it. What a rep tagged the reply as outranks how it was read.
    stopped = _STOP_OUTCOMES.get(enrollment.stop_reason or "")
    if stopped and done and done[-1].state == SENT:
        done[-1].state, done[-1].reply_label = stopped, STOP_REASONS.get(enrollment.stop_reason or "")
    answered = next((touch for touch in reversed(done) if touch.reply_label), None)
    if enrollment.reply_tone in (POSITIVE, NEGATIVE) and answered is not None:
        answered.state = enrollment.reply_tone
    return _current(enrollment, coming if open_ else [], len(steps))


def _current(enrollment: Any, coming: list[Touch], of: int) -> Current:
    if enrollment.status in ("stopped", "removed", "completed"):
        reason = STOP_REASONS.get(enrollment.stop_reason or "")
        word = "Finished" if enrollment.status == "completed" else "Stopped"
        return Current(label=f"{word} · {reason}" if reason and enrollment.status != "completed" else word)
    upcoming = coming[0] if coming else None
    # The side tasks come before the step the campaign is waiting on, so name the next with a date when there is one.
    dated = next((touch for touch in coming if touch.at), upcoming)
    step = enrollment.current_step or None
    label = f"Step {step} of {of}" if step and enrollment.status == "active" else ENROLLMENT_STATUSES.get(enrollment.status, enrollment.status)
    # While it's paused nothing is next, whatever date a step still carries.
    if enrollment.status == "paused" or dated is None:
        return Current(label=label, step=step, of=of or None)
    return Current(label=label, step=step, of=of or None, next_label=dated.step_name, next_at=dated.at)


def build(contact: Any, activities: list[Any], names: dict[uuid.UUID, str], *, link: Any | None = None, enrollment: Any | None = None, steps: list[Any] | None = None, runs: list[Any] | None = None, tasks: dict[Any, Any] | None = None, summary_of: Any = None) -> PersonRow:
    touches = _from_activities(activities, contact.email, names)
    _apply_linkedin(touches, contact, link)
    current = None
    if enrollment is not None:
        current = _apply_campaign(touches, enrollment, steps or [], runs or [], tasks or {}, summary_of or (lambda _step, _first: None), link)
    _apply_contact_marks(touches, contact)
    earlier = max(0, len(touches) - MOST_TOUCHES)
    return PersonRow(touches=touches[-MOST_TOUCHES:], earlier=earlier, current=current)


def latest_state(touches: list[Touch], since: datetime | None) -> str:
    """How it's gone with them since a campaign began: their latest answer, else whether anything's gone yet."""
    done = [touch for touch in touches if touch.state != PLANNED and (since is None or (touch.at is not None and touch.at >= since))]
    answered = [touch for touch in done if touch.state in (POSITIVE, NEGATIVE, MEETING)]
    return answered[-1].state if answered else SENT if done else PLANNED


def summarize(rows: list[PersonRow]) -> dict[str, Any]:
    """The line above the grid: "6 people, 6 reached, 2 positive (touches 3 and 4), 1 not interested, 3 no reply yet"."""
    reached = positive = negative = 0
    positive_touches: set[int] = set()
    for row in rows:
        done = [touch for touch in row.touches if touch.state != PLANNED]
        if not done:
            continue
        reached += 1
        answered = [(index, touch) for index, touch in enumerate(row.touches, start=row.earlier + 1) if touch.state in (POSITIVE, MEETING, NEGATIVE)]
        if not answered:
            continue
        number, last = answered[-1]
        if last.state == NEGATIVE:
            negative += 1
        else:
            positive += 1
            positive_touches.add(number)
    return {"people": len(rows), "reached": reached, "positive": positive, "negative": negative, "no_reply": reached - positive - negative, "positive_touches": sorted(positive_touches)}
