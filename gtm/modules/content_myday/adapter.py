"""The ONE adapter that says which piece or slot is in which step on a person now.

Today it reads what exists: the shared next-action resolver (``content_sequences.piece_next``), ``queues`` (who waits on a piece, who makes it live) and the piece status. When Plan slots (track D) and the
per-run step state (track H) land, only this file changes: ``StepOn`` stays the same, so the endpoint and the screen do not. It reads only; it creates no task, no copy, no notification, and starts nothing.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, timedelta

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.content import piece_extras, queues
from gtm.modules.content_plan import access as content_plan_access
from gtm.modules.content.models import ContentPieceRecord as Piece
from gtm.modules.content_plan import research, slots, step_person
from gtm.modules.content_sequences import piece_next, run_template
from gtm.modules.content_sequences.agent_gate import STATE as NEEDS_ATTENTION
from gtm.modules.content_sequences.models import ContentRunRecord as Run
from gtm.modules.content_sequences.models import ContentSequenceRecord as Sequence
from gtm.modules.marketing_plan import channel_template, program_match
from gtm.modules.myday import marketing_words
from gtm.modules.marketing_plan.models import ChannelRecord

# The resolver's step kinds (and the piece status behind them) in the names the channel types give their steps.
ATTENTION_STEP = "Needs attention"
ATTENTION_TAIL = "Open the piece to fix the brief or write it yourself."
STEP_NAMES = {"plan_slot": ("Topic and brief",), "research": ("Research",), "theme_request": ("Topic and brief",), "agent": ("Draft",), "draft": ("Draft",), "review": ("Author review",), "approve": ("Approval",), "publish": ("Publish",)}


@dataclass(frozen=True)
class StepOn:
    """A piece or slot whose current step is on the viewer."""

    kind: str  # piece | slot
    id: uuid.UUID
    title: str
    channel_id: uuid.UUID
    step: str
    due_on: date | None
    state: str
    sentence: str | None
    screen: str  # piece | plan | research
    target_id: str
    suffix: str = ""  # a slot can be on two people at once (brief with the planner, keyword set with the researcher): one line per step
    is_test: bool = False  # a TEST-titled piece of a new-flow channel


def name_of(kind: str | None, on_steps: list[str], fallback: str) -> str:
    """The channel's own name for a step of this kind (its steps may be renamed or switched off); the resolver's label when the channel has none."""
    for want in STEP_NAMES.get(kind or "", ()):
        found = next((s for s in on_steps if s.strip().lower() == want.lower()), None)
        if found:
            return found
    return fallback


def _kind_of(piece: Piece) -> str:
    if piece.status == "in_review":
        return "approve"
    if piece.status == "approved":
        return "publish"
    return "draft" if not (piece.body or "").strip() else "review"


HAND_OVER = {  # a NEW-FLOW piece (a run with no sequence) says what the person holding it does now, from the piece's own status, so each hand-over reads the same for author, approver and publisher
    "review": "Draft ready. Read it, edit it, then send it for review.",
    "approve": "In review. Read it, then approve it or send it back.",
    "publish": "Approved. Make it live, then mark it posted.",
    "sent_back": "Sent back with changes. Fix them, then send it for review again.",
}


def hand_over_of(piece: Piece, kind: str) -> str | None:
    return HAND_OVER["sent_back"] if piece.status == "sent_back" else HAND_OVER.get(kind)


def _fallback(kind: str) -> str:
    return {"approve": "Approval", "publish": "Publish", "draft": "Draft", "review": "Author review"}.get(kind, "Draft")


async def pieces_on(session: AsyncSession, viewer_id: uuid.UUID, channels: dict[str, ChannelRecord], steps_of: dict[uuid.UUID, list[str]], today: date) -> list[StepOn]:
    """Pieces of the given channels (by loose name key) whose step is on the viewer: waiting on them to write or fix it, to approve it, or to make it live (the Review & send queues' own rules)."""
    writing = (Piece.owner_id == viewer_id) & Piece.status.in_(queues.DRAFTING_STATUSES)  # a draft, or sent back: with its owner
    mine = or_(writing, (Piece.approver_id == viewer_id) & (Piece.status == "in_review"), (queues.publisher_expr() == viewer_id) & (Piece.status == "approved"))  # the Review & send queues' own rules, test titles kept: a TEST piece is shown only for a new-flow channel (below)
    out: list[StepOn] = []
    found = list((await session.scalars(select(Piece).where(mine).order_by(Piece.updated_at.desc(), Piece.id))).all())
    seen = {p.id for p in found}
    for piece in (await session.scalars(select(Piece).where(Piece.status == "in_review", queues.not_test()).order_by(Piece.updated_at.desc(), Piece.id))).all():  # the person named on the channel's approval step, whoever the approver column holds
        if piece.id not in seen and viewer_id in (await step_person.piece_people(session, piece))[1]:
            found.append(piece)
    for piece in found:
        run = await piece_extras.run_of(session, piece.id)
        new_flow = run is not None and run.sequence_id is None  # a slot's piece: no sequence anywhere
        channel = channels.get(program_match.channel_key(piece.channel, loose=True)) or (channels.get(program_match.channel_key(run.channel_key, loose=True)) if new_flow and run.channel_key else None)  # the run's own channel when the piece's text names it differently
        if channel is None or (queues.is_test_title(piece.title) and not new_flow):
            continue  # an old-flow test piece stays hidden, as before
        resolved = await piece_next.resolved(session, piece, today, viewer_id, "my_day")
        if resolved is not None and not (piece.body or "").strip() and piece_next.empty_step(resolved, lambda _i: "someone", viewer_id) == "the agent drafts it":
            continue  # the agent is on it: nobody's step
        if piece_next.waits_for_theme(resolved) and resolved is not None and resolved.who not in (None, viewer_id):
            continue  # someone else chooses the theme
        kind = _kind_of(piece)
        by_status = new_flow and piece.status in ("in_review", "approved")  # the piece's status wins over the resolver's step: the approver's step is Approval, the publisher's is Publish, never the author's "Author review"
        step = name_of(kind if by_status else (resolved.kind if resolved is not None and resolved.kind in STEP_NAMES else kind), steps_of.get(channel.id, []), (resolved.label if resolved is not None and resolved.label and not by_status else _fallback(kind)))
        said = hand_over_of(piece, kind) if new_flow and kind != "draft" else None
        out.append(StepOn("piece", piece.id, piece.title, channel.id, step, resolved.due_on if resolved is not None else None, resolved.state if resolved is not None else "on_track",
                          said or (piece_next.one_line(resolved) if resolved is not None and resolved.kind != "part_of" else None), "piece_new" if new_flow else "piece", str(piece.id), "", queues.is_test_title(piece.title)))
    return out


async def slots_on(session: AsyncSession, viewer_id: uuid.UUID, channels: dict[str, ChannelRecord], steps_of: dict[uuid.UUID, list[str]], today: date, access: dict[str, bool]) -> list[StepOn]:
    """Plan slots still To plan, on the viewer: the brief is on the slot's owner (Plan), the keyword set is on the channel's researcher (Research). Only for a viewer who may open that page, only channels with the
    new flow on. In-queue slots wait for their day (nobody's step) and triggered ones are the piece's. Read only: it reads the rows Plan and Research already keep."""
    rows = (await session.execute(select(Run, Sequence).outerjoin(Sequence, Sequence.id == Run.sequence_id).where(Run.slot_state == "to_plan").order_by(Run.publish_on, Run.period_start))).all()
    named = (await content_plan_access.people(session))["researchers"]
    out: list[StepOn] = []
    for run, seq in rows:
        channel = channels.get(program_match.channel_key(run_template.channel_name(run, seq), loose=True))  # a new-flow slot has no sequence: its channel is the run's own key
        if channel is None:
            continue
        brief = slots.brief_of(run)
        rset = await research.get_set(session, run.id)
        state = rset.state if rset is not None else "none"
        missing = slots.missing_of(brief, state)
        waits_research = brief.keyword_source == "approved_set" and state != "approved"
        due = run.period_start
        late = "late" if due < today else "due_soon" if due - today <= timedelta(days=3) else "on_track"
        title = f"{(brief.topic or '').strip() or 'New slot'}" + (f" ({run.publish_on.strftime('%-d %b')})" if run.publish_on else "")
        owner = step_person.planner_of(channel, seq)
        if viewer_id == owner and [m for m in missing if not m.startswith("An approved keyword set")]:
            out.append(StepOn("slot", run.id, title, channel.id, name_of("plan_slot", steps_of.get(channel.id, []), "Topic and brief"), due, late, "To fill in: " + "; ".join(m for m in missing if not m.startswith("An approved keyword set")) + ".", "plan", str(run.id), ":plan"))
        researcher = ((channel.setup or {}).get("sections") or {}).get("People", {}).get("researcher")
        researchers = {uuid.UUID(researcher)} if researcher else set(named)
        if waits_research and viewer_id in researchers:
            out.append(StepOn("slot", run.id, title, channel.id, name_of("research", steps_of.get(channel.id, []), "Research"), due, late, "The keyword set is " + ("waiting for review." if state == "suggested" else "to be made."), "research", str(run.id), ":research"))
    return out


def reason_of(message: str | None) -> str:
    """Studio's reason in plain words, from the run's message ("Needs attention: <why>. Nothing was retried or spent. ..."): the prefix and the sentences about the retry and the task dropped, codes taken out."""
    said = (message or "").strip().split(". Nothing was retried", 1)[0].strip()
    if said.lower().startswith(ATTENTION_STEP.lower()):
        said = said[len(ATTENTION_STEP):].lstrip(" :")
    return marketing_words.plain_text(said.rstrip("."), 1) or "the agent's answer could not be used"


def _slot_owner(channel: ChannelRecord) -> uuid.UUID | None:
    template = channel_template.template_of(channel.setup)
    return (template.owner_id if template is not None and template.owner_id else None) or channel.owner_user_id


async def _slots_in_attention(session: AsyncSession, channels: dict[str, ChannelRecord]) -> list[tuple[Run, ChannelRecord]]:
    rows = (await session.scalars(select(Run).where(Run.slot_state == "triggered", Run.sequence_id.is_(None), Run.piece_id.is_(None), (Run.agent_state == NEEDS_ATTENTION) | ((Run.agent_state == "waiting") & Run.agent_message.is_not(None) & (Run.agent_message != slots.WAITING_NOTE))).order_by(Run.period_start, Run.id))).all()
    found = [(run, channels.get(program_match.channel_key(run.channel_key, loose=True))) for run in rows]
    return [(run, channel) for run, channel in found if channel is not None]


async def attention_on(session: AsyncSession, viewer_id: uuid.UUID, channels: dict[str, ChannelRecord], steps_of: dict[uuid.UUID, list[str]], today: date) -> list[StepOn]:
    """A new-flow run whose agent answer broke its contract (run.agent_state is Needs attention, Studio's reason in agent_message): ONE line for the piece's owner, opening the new piece page. The service drops the
    piece's normal current-step line. A run with no piece yet has no page to open, so it gives no line. Read only."""
    rows = (await session.execute(select(Run, Sequence, Piece).outerjoin(Sequence, Sequence.id == Run.sequence_id).join(Piece, Piece.id == Run.piece_id)
                                  .where(Run.agent_state == NEEDS_ATTENTION, Piece.owner_id == viewer_id, queues.not_test()).order_by(Run.period_start, Run.id))).all()
    out: list[StepOn] = []
    for run, channel in await _slots_in_attention(session, channels):  # a started slot with NO piece yet: ONE line for the channel's owner, opening Plan
        owner = _slot_owner(channel)
        if owner != viewer_id:
            continue
        brief = slots.brief_of(run)
        title = f"{(brief.topic or '').strip() or 'New slot'}" + (f" ({run.publish_on.strftime('%-d %b')})" if run.publish_on else "")
        out.append(StepOn("slot", run.id, title, channel.id, ATTENTION_STEP, run.period_start, "late" if run.period_start < today else "waiting", f"{ATTENTION_STEP}: {reason_of(run.agent_message)}.", "plan", str(run.id), ":attention"))
    for run, seq, piece in rows:
        channel = channels.get(program_match.channel_key(piece.channel or (seq.channel if seq is not None else run.channel_key), loose=True))  # a new-flow slot has no sequence
        if channel is None:
            continue
        out.append(StepOn("piece", piece.id, piece.title, channel.id, ATTENTION_STEP, run.period_start, "late" if run.period_start < today else "waiting",
                          f"{ATTENTION_STEP}: {reason_of(run.agent_message)}. {ATTENTION_TAIL}", "piece_new", str(piece.id)))
    return out


async def projects_on(session: AsyncSession, viewer_id: uuid.UUID, channels: dict[str, ChannelRecord], today: date) -> list[StepOn]:
    """A PROJECT slot (people steps, no draft, no piece): ONE line for the person its CURRENT step is on, opening Plan. Read only."""
    from gtm.modules.content_plan import project  # lazy: keeps the worker's import order

    rows = (await session.scalars(select(Run).where(Run.slot_state == "triggered", Run.sequence_id.is_(None), Run.brief["project"].as_boolean().is_(True)).order_by(Run.period_start, Run.id))).all()
    out: list[StepOn] = []
    for run in rows:
        channel = channels.get(program_match.channel_key(run.channel_key, loose=True))
        if channel is None:
            continue
        steps = await project.steps_of(session, run)
        _, row = project.current(steps, run)
        if row is None or project.who_of(row) != viewer_id:
            continue
        brief = slots.brief_of(run)
        due = run.period_start + timedelta(days=row.offset_days)
        title = f"{(brief.topic or '').strip() or 'New project'}" + (f" ({run.publish_on.strftime('%-d %b')})" if run.publish_on else "")
        out.append(StepOn("slot", run.id, title, channel.id, project.label_of(row), due, "late" if due < today else "on_track", project.sentence(steps, run) + ".", "plan", str(run.id), ":project"))
    return out
