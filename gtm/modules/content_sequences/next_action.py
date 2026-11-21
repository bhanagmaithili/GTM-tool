"""The ONE "next action" rule for a content sequence: which step of this period a person has next, how late it is, and where Take action opens.

Pure (`resolve`): it takes plain facts and returns a `Resolved`, so a test can put the Sequences page, My day and Review & send side by side and see they say the same thing. The page's
rows and the "runs in progress" read both use it. A step the pipeline already completed (the theme the agent drafted from, the draft itself) is never shown as a person's late step, even
while its task row is still open: the screen reads the work that was done, not a task nobody closed. Read only; Marketing only.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field, replace
from datetime import date, datetime

from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.modules.content_sequences.models import ContentStepRecord as Step

DRAFTED = ("drafted", "package_queued", "packaged", "package_failed")  # the agent's draft has landed in Review & send
DONE_PIECE = ("approved", "posted")
DUE_SOON_DAYS = 3
RESEARCH_WAIT = "Not started: add research notes"  # how a comparison page run that cannot draft for want of the rival and research says so (research_inputs.gap_message starts with it)
RESEARCH_LINE = "Add research notes about the rival, then press Draft now"
PART_OF = "part_of"  # the kind of a piece's resolved step when only its sequence is known (piece_next)
NO_TEXT = "The agent returned no text"
STORED_WORDS = {"Studio finished but sent back no draft text": NO_TEXT}  # stored agent errors shown in plain words at display time (the record keeps its text)
DRAFT_NOW_WHERE = " in Sequences (Edit, Periods)"  # the Draft now button lives on the Sequences page: any other screen says where
PACKAGE_AGAIN_WHERE = "The button is in the piece's publish box (Take action opens it), or in Sequences (Edit, Periods)."  # M-1.2: where Package again is, so the row never names a button nobody can see
RIVAL = "Needs a named rival and research. A comparison cannot be drafted without them."


@dataclass
class OpenTask:
    task_id: uuid.UUID
    due_on: date | None
    assignee: uuid.UUID | None


@dataclass
class Facts:
    seq: Sequence
    steps: list[Step]
    run: Run | None
    piece: Piece | None
    tasks: dict[uuid.UUID, OpenTask]  # step id -> its open task
    names: dict[uuid.UUID, str]  # user id -> name
    today: date
    submitted_at: datetime | None = None  # when the piece last went into review
    rival_missing: bool = False
    checker_items: int = 0
    viewer_id: uuid.UUID | None = None  # who is looking: the writer is told "You write it" instead of their own name (additive; None = third person)
    surface: str = "sequences"  # sequences | review_send | my_day | drawer: the words are the same everywhere except WHERE the Draft now button is (see with_location)


THEME_WAIT = "Waiting for a theme"  # how a run that cannot draft yet for want of a theme says so (agent.WAIT_FOR_THEME starts with it)


@dataclass
class Resolved:
    state: str  # late | due_soon | waiting | on_track
    headline: str
    sentence: str
    position: int = 0
    label: str | None = None
    who: uuid.UUID | None = None
    due_on: date | None = None
    days_late: int = 0
    task_id: uuid.UUID | None = None
    piece_id: uuid.UUID | None = None
    focus: str | None = None
    states: list[str] = field(default_factory=list)  # one per step: done | current | todo
    kind: str | None = None  # the current step's kind (theme_request, agent, review, ...), set by piece_next for a piece-based row


def plain_step(st: Step) -> str:
    """The step in plain words; the label the person typed wins."""
    if st.label:
        return st.label
    return {"theme_request": "Choose the theme", "agent": "Draft", "review": "Review", "approve": "Approve", "publish": "Make live and mark posted", "share_kit": "Share kit"}.get(st.kind, st.kind.replace("_", " ").capitalize())


def pipeline_done(kind: str, run: Run) -> bool:
    """True when the pipeline has already done what this step's task asks, so the task is no longer a person's work."""
    if kind == "agent":
        return run.agent_state in DRAFTED
    return kind == "theme_request" and bool((run.theme or "").strip()) and run.agent_state in DRAFTED


def _status(f: Facts) -> str | None:
    return f.piece.status if f.piece is not None else None


def has_theme(run: Run, steps: list[Step]) -> bool:
    """The run has its theme and an agent step that drafts from it."""
    return bool((run.theme or "").strip()) and any(st.kind == "agent" for st in steps)


def step_done(st: Step, f: Facts) -> bool | None:
    """True done, False still to do, None the agent is on it (nobody's task)."""
    run, ps, has_task = f.run, _status(f), st.id in f.tasks
    assert run is not None  # noqa: S101
    if st.kind == "theme_request":
        return (not has_task) or pipeline_done("theme_request", run) or has_theme(run, f.steps)  # a theme on the run is what the agent needs: a theme task still open beside it is stale, never "waiting for a theme"
    if st.kind == "agent":
        if pipeline_done("agent", run) or ps in ("in_review", *DONE_PIECE):
            return True
        if st.agent and run.agent_state in ("waiting", "queued") and not has_task:
            return None
        return not has_task and st.agent is None and ps is not None and ps != "draft"
    if st.kind in ("review", "approve"):
        return ps in DONE_PIECE
    if st.kind == "publish":
        return ps == "posted" or (f.piece is not None and f.piece.publish_state == "live")
    return not has_task


def _first(name: str | None) -> str:
    return (name or "Someone").split(" ")[0]


def _days(n: int) -> str:
    return f"{n} day{'' if n == 1 else 's'}"


def _short(d: date) -> str:
    return f"{d.day} {d.strftime('%b')}"


def _timed(f: Facts, st: Step, due: date | None, sentence: str, who: uuid.UUID | None, **where) -> Resolved:
    """A person's step with a day: late, due within three days, or on track."""
    late = (f.today - due).days if due and due < f.today else 0
    soon = due is not None and not late and (due - f.today).days <= DUE_SOON_DAYS
    state, head = ("late", f"{_days(late)} late.") if late else ("due_soon", f"Due {_short(due)}.") if soon and due else ("on_track", "On track.")
    if state == "on_track" and due:
        sentence = f"{sentence} Due {_short(due)}."
    return Resolved(state, head, sentence, st.position, plain_step(st), who, due, late, **where)


def plain_stored(text: str) -> str:
    """A stored agent error in plain words (STORED_WORDS)."""
    for raw, plain in STORED_WORDS.items():
        text = text.replace(raw, plain)
    return text


def with_location(text: str, surface: str) -> str:
    """"press Draft now" on the Sequences page itself; on any other surface (Review & send row, piece drawer, My day) it says where the button is. The ONE allowed difference between screens."""
    if surface == "sequences":
        return text
    return re.sub(r"(press(?:es)? Draft now)(?! in Sequences)", r"\1" + DRAFT_NOW_WHERE, text)


def resolve(f: Facts) -> Resolved:
    """This period's next step in the viewer's words (see ``_resolve``): stored agent errors made plain and the Draft now location added for screens other than Sequences."""
    out = _resolve(f)
    return replace(out, sentence=with_location(plain_stored(out.sentence), f.surface))


def _resolve(f: Facts) -> Resolved:
    """This period's current step and what to say about it. A sequence with no run yet has nothing to do until its next period."""
    seq, run = f.seq, f.run
    if run is None:
        return Resolved("on_track", "On track.", "No piece yet. The next one is made when its period starts.")
    marks: list[bool | None] = [step_done(st, f) for st in f.steps]
    now = next((i for i, m in enumerate(marks) if m is not True), None)
    states = ["done" if m is True else "todo" for m in marks]
    if now is None:
        return Resolved("on_track", "On track.", "This period is complete. Nothing is left to do.", len(f.steps), None, states=states, piece_id=f.piece.id if f.piece else None)
    states[now] = "current"
    st, task, piece = f.steps[now], f.tasks.get(f.steps[now].id), f.piece
    who = (task.assignee if task else None) or st.user_id or seq.owner_id
    name = _first(f.names.get(who)) if who else "Someone"
    keep = {"states": states, "piece_id": piece.id if piece else None}
    if marks[now] is None:  # the agent is drafting (or waiting on an input only a person can give)
        msg = (run.agent_message or "").strip()
        stuck = run.agent_state == "waiting" and not msg.startswith("Drafting")
        if stuck and msg.startswith(THEME_WAIT) and (run.theme or "").strip():
            msg = "Waiting for the agent: it drafts once the theme is in."  # the stored message is older than the theme: never say "waiting for a theme" when one is set
        if stuck:
            return Resolved("waiting", "Waiting.", msg, st.position, plain_step(st), seq.owner_id, **keep)
        return Resolved("on_track", "On track.", "The agent is drafting this period's piece. It lands in Review & send for the approver.", st.position, plain_step(st), **keep)
    if st.kind == "theme_request" and task is not None:
        if seq.piece_kind == "comparison_page" and f.rival_missing:
            return _timed(f, st, task.due_on, RIVAL, who, task_id=task.task_id, piece_id=piece.id if piece else None, focus="research-notes" if piece else None, states=states)
        text = f"Waiting for a theme. {name} picks one" + ("; the agent then drafts." if any(s.kind == "agent" and s.agent for s in f.steps) else ".")
        return _timed(f, st, task.due_on, text, who, task_id=task.task_id, states=states)
    if st.kind in ("review", "approve") and piece is not None and piece.status == "in_review":
        approver = piece.owner_id or piece.approver_id
        since = (f.today - f.submitted_at.date()).days if f.submitted_at else 0
        head = f"In review {_days(since)}." if since > 0 else "In review today."
        read = f" Read the {f.checker_items} Checker item{'' if f.checker_items == 1 else 's'} first." if f.checker_items else ""
        return Resolved("waiting", head, f"{_first(f.names.get(approver))} to approve.{read}", st.position, plain_step(st), approver, **keep, focus="approve")
    if st.kind in ("review", "approve", "publish") and piece is not None and piece.status in ("draft", "sent_back"):  # a draft with its author, or sent back
        owner = piece.owner_id or piece.author_id
        agent_draft = run.agent_state in DRAFTED and piece.status == "draft"
        what = "Sent back. {n} fixes it and sends it for review again." if piece.status == "sent_back" else "Agent draft ready. {n} reads and edits it, then sends it for review." if agent_draft else "The draft is with {n}: read it, then send it for review."
        return Resolved("waiting", "Waiting.", what.format(n=_first(f.names.get(owner))), st.position, plain_step(st), owner, **keep, focus="edit" if piece.status == "draft" else None)
    if st.kind == "publish" and piece is not None and piece.status == "approved":
        staged = piece.publish_state in ("staged", "edited")
        packed = "Approved and packaged. " if run.agent_state == "packaged" else "Approved. "
        text = f"Packaging failed: press Package again. {PACKAGE_AGAIN_WHERE}" if run.agent_state == "package_failed" else f"On staging in Framer. {name} deploys it; it is marked posted when the website shows it live." if staged else f"{packed}{name} makes it live, then marks it posted."
        due = task.due_on if task else date.fromordinal(run.period_start.toordinal() + st.offset_days)
        return _timed(f, st, due, text, who, task_id=None, focus="publish", **keep)
    if task is not None:
        reason = re.search(r"\(([^)]{3,120})\)", plain_stored(run.agent_message or "")) if run.agent_state == "failed" else None
        attention = run.agent_state == "needs_attention"  # Slice 0: a new-flow channel's draft that failed Studio's contract; the run's message carries Studio's own reason
        said = plain_stored(run.agent_message or "").split(". Nothing was")[0].rstrip(".") if attention else ""
        why = reason.group(1).rstrip(".") if reason else None
        me = f.viewer_id is not None and who == f.viewer_id
        writer = "You" if me else name
        again = "press Draft now" if me else "presses Draft now"
        failed = f"{NO_TEXT}. {writer} {'write' if me else 'writes'} it, or {again}." if why == NO_TEXT else f"The agent could not write this draft{f' ({why})' if why else ''}. {writer} {'write' if me else 'writes'} it, or {again} again."
        failed = f"{said}. {writer} {'write' if me else 'writes'} it, or {again} again." if attention else failed
        what = {"agent": failed if run.agent_state in ("failed", "needs_attention") else f"The agent couldn't draft this period. {writer} {'draft' if me else 'drafts'} it.", "approve": "{n} approves it."}.get(st.kind, "{n}: " + plain_step(st) + ".")
        if st.kind == "agent" and run.agent_state in ("failed", "needs_attention") and piece is not None and piece.status in ("draft", "sent_back"):  # M-1.1: the failed agent draft left a piece (empty): Take action opens it to write in; the task stays beside it as a reminder
            return _timed(f, st, task.due_on, what.format(n=name), who, piece_id=piece.id, focus="edit", states=states)
        return _timed(f, st, task.due_on, what.format(n=name), who, task_id=task.task_id, states=states, piece_id=piece.id if piece else None)
    return Resolved("on_track", "On track.", f"Next: {plain_step(st)}.", st.position, plain_step(st), who, **keep)
