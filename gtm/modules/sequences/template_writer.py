"""Write the template with AI (Rakesh, 14 Nov 2026): in the step editor the rep describes the template they want, a Studio agent writes it with
the merge fields in place, and Convert to template puts it into the step, where it is edited like any other.

The agent gets the description, the channel, the fields, the team's voice and what the message writer is given about Beacon (the sales
library's facts and proof points, the writing rules), so it can say what Beacon does. It gets nothing about any prospect or account. Its
answer is checked here before the rep sees it: only known fields, no bracket placeholders, within length. When it declines, the rep is told
what it needs in plain words and can add that and ask again. Nothing is saved to the sequence by this module."""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from gtm.modules.outreach import draft_check, drafter, pieces, writing_store
from gtm.modules.prompts import service as prompts
from gtm.modules.prompts.vocabulary import EMAIL_NEW, EMAIL_REPLY, LINKEDIN_CONNECT, LINKEDIN_MESSAGE, VOICE
from gtm.modules.sequences.merge import MAX_PIECES, PIECE, PIECE_SYNTAX, PIECE_WORDS, piece_problems, pieces_in, unknown_fields
from gtm.modules.sequences.models import SequenceRecord, TemplateDraftRecord
from gtm.modules.sequences.service import get
from gtm.modules.sequences.template_schemas import TemplateAsk, TemplateDraft, TemplateVariable, TemplateWriterState
from gtm.modules.sequences.vocabulary import MERGE_FIELDS
from gtm.modules.sourcing.models import StudioJobSlotRecord, StudioRunRecord
from gtm.platform.auth import Actor
from gtm.integrations.studio import StudioError
from gtm.platform import workspace
from gtm.platform.errors import Conflict, NotFound

_t = TemplateDraftRecord
SLOT = "template_writer"
MODE = "template"
# declined: the writer answered that it can't write this from what it was told. The rep adds what's missing and asks again; nothing broke.
WRITING, WRITTEN, FAILED, DECLINED = "writing", "written", "failed", "declined"
GIVE_UP_AFTER = timedelta(minutes=10)
OFF = "The template writer is switched off or has no agent yet. An admin can set it in Settings > Agents & Workflows."
NO_ANSWER = "The writer didn't answer. Ask again."
PIECE_HELP = (
    f"Written for each person from what the CRM knows about them and their company. Everything outside the braces goes exactly as you wrote it. Up to {MAX_PIECES} in a step, "
    f"in the body or a LinkedIn note, each with an instruction of {PIECE_WORDS[0]} to {PIECE_WORDS[1]} characters. If nothing credible is known for someone, their message is held for you with the gap showing."
)
WHEN_BLANK = "If a variable is blank for someone, their message is held for you to fix. It is never sent with a gap."
FILLS = {
    "first_name": "the prospect's first name", "last_name": "the prospect's last name", "company": "the prospect's company", "title": "the prospect's job title",
    "sender_first_name": "the first name of the rep sending it", "sender_name": "the full name of the rep sending it",
    "event_name": "the name of the event this was started from", "event_dates": "the event's dates", "event_stand": "our stand at the event",
    "event_pass_offer": "the pass offer for the event", "last_touch": "when we last spoke or wrote to them", "deal_topic": "what their open deal is about",
}  # fmt: skip
# The agent's own prompt is tighter (an email of 60 to 120 words, a connection note under 200 characters); these only bound what the CRM accepts.
LIMITS = {"subject_max_chars": 120, "body_max_words": 150, "linkedin_connect_max_chars": 300}
_PROMPT_KEY = {"linkedin_connect": LINKEDIN_CONNECT, "linkedin_message": LINKEDIN_MESSAGE}
# [First name], [Company], [your topic]: a gap the agent left for a person to fill, which a template must not have.
_BRACKET = re.compile(r"\[[A-Za-z][^\]\n]{0,40}\]")
# "Please provide what Beacon helps teams do." reads as an order with nowhere to answer it. Shown as what's missing, beside a box to add it.
_ASKING = re.compile(r"^\s*(?:please\s+)?(?:provide|add|include|share|specify|supply|describe|tell (?:me|us)|give (?:me|us))(?:\s+|$)(?:with\s+)?", re.IGNORECASE)
NO_REASON = "It didn't say what it needs. Say more about who the template is for and what it should get across."


EVENT_FIELDS = ("event_name", "event_dates", "event_stand", "event_pass_offer", "last_touch", "deal_topic")  # filled only for people started from an event (sequences/event_merge.py)


def variables(of: str = workspace.SALES) -> list[TemplateVariable]:
    """What a template can hold. The six event fields are offered only in the Marketing workspace, where sequences are started from events; Sales and Partnerships see what they always did."""
    return [TemplateVariable(key=key, label=label, fills=FILLS.get(key, label)) for key, label in MERGE_FIELDS.items() if of == workspace.MARKETING or key not in EVENT_FIELDS]


async def _slot(session: AsyncSession) -> StudioJobSlotRecord | None:
    slot = await session.get(StudioJobSlotRecord, SLOT)
    return slot if slot is not None and slot.ready else None


async def state(session: AsyncSession, actor: Actor) -> TemplateWriterState:
    why = "Not while viewing as someone else." if actor.impersonated_by else None if await _slot(session) is not None else OFF
    return TemplateWriterState(ready=why is None, why_not=why, variables=variables(workspace.current(session)), when_blank=WHEN_BLANK, pieces_ready=await pieces.usable_slot(session, workspace.current(session)) is not None,
                               max_pieces=MAX_PIECES, piece_syntax=PIECE_SYNTAX, piece_help=PIECE_HELP)  # fmt: skip


def _view(row: TemplateDraftRecord, now: datetime) -> TemplateDraft:
    gave_up = row.status == WRITING and row.asked_at <= now - GIVE_UP_AFTER
    return TemplateDraft(id=row.id, channel=row.channel, status=FAILED if gave_up else row.status, subject=row.subject, body=row.body, note=NO_ANSWER if gave_up else row.note, asked_at=row.asked_at)


async def ask(session: AsyncSession, actor: Actor, sequence_id: uuid.UUID, body: TemplateAsk, now: datetime) -> TemplateDraft:
    """Queue one run for one template. Only whoever can edit the sequence can ask."""
    sequence = await get(session, actor, sequence_id, edit=True)
    if actor.impersonated_by:
        raise Conflict("Not while viewing as someone else.")
    slot = await _slot(session)
    if slot is None:
        raise Conflict(OFF)
    row = _t(id=uuid.uuid4(), user_id=actor.user_id, sequence_id=sequence.id, channel=body.channel, description=body.description, in_thread=body.in_thread and body.channel == "email",
             step_number=body.step_number, status=WRITING, asked_at=now, updated_at=now)  # fmt: skip
    run = StudioRunRecord(id=uuid.uuid4(), job_slot=slot.key, workflow_id=slot.studio_id, status="queued", is_test=False, started_by_id=actor.user_id, queued_at=now, counts={"templates": 1}, skipped=[],
                          request={"mode": MODE, "template_id": str(row.id)})  # fmt: skip
    row.run_id = run.id
    session.add_all([row, run])
    await session.commit()
    return _view(row, now)


async def read(session: AsyncSession, actor: Actor, draft_id: uuid.UUID, now: datetime) -> TemplateDraft:
    row = await session.get(_t, draft_id)
    if row is None or row.user_id != actor.user_id:
        raise NotFound("No such template.")
    return _view(row, now)


async def _row_of(session: AsyncSession, run: StudioRunRecord) -> TemplateDraftRecord | None:
    return await session.scalar(select(_t).where(_t.run_id == run.id))


async def build(session: AsyncSession, run: StudioRunRecord, now: datetime) -> dict[str, Any]:
    """What the agent is given. No prospect, no account: a description and the rules of a template."""
    row = await _row_of(session, run)
    if row is None:
        raise StudioError("That template request has gone since it was asked for.")
    written = await prompts.load_all(session)
    kind = written[_PROMPT_KEY.get(row.channel, EMAIL_REPLY if row.in_thread else EMAIL_NEW)]
    sequence = await session.get(SequenceRecord, row.sequence_id)
    of = sequence.workspace if sequence is not None else workspace.SALES
    return {
        # The same Beacon context the message writer has, so a template can say what Beacon does. Still nothing about any prospect.
        # Anything about each prospect is written as an AI piece, never asked for (Rakesh, 14 Nov): the writer has no prospect and must not decline for that.
        # While the piece writer is off the editor warns that drafts from such a step are held for the rep.
        "ai_piece_syntax": PIECE_SYNTAX, "max_ai_pieces": MAX_PIECES, "ai_piece_instruction_chars": list(PIECE_WORDS), "ai_pieces_on": await pieces.usable_slot(session, of) is not None,
        **await drafter.library_for(session, of), "workspace": of, "writing_rules": writing_store.for_agent(await writing_store.load(session), draft_check.kind_of(row.channel), of),
        "mode": MODE, "request_id": str(row.id), "channel": row.channel, "description": row.description, "step_number": row.step_number, "is_reply_in_thread": row.in_thread,
        "variables": [{"key": one.key, "fills": one.fills} for one in variables(of)], "variable_syntax": "{{key}}", "team_prompt": prompts.compose(written[VOICE], kind), "limits": LIMITS,
    }  # fmt: skip


def _text(value: Any) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


def needs(said: str | None) -> str:
    """The writer's reason for declining, as what is missing rather than an order: "what Beacon helps teams do", not "Please provide what..."."""
    plain = _ASKING.sub("", said or "").strip()
    return (plain[0].upper() + plain[1:]) if plain else NO_REASON


def check(channel: str, subject: str | None, body: str | None) -> str | None:
    """Why this answer can't be offered as a template, or None."""
    if not body:
        return "The writer gave no words."
    if unknown := unknown_fields(subject, body):
        return f"It used a variable that doesn't exist: {', '.join('{{' + key + '}}' for key in unknown)}."
    if pieces_in(subject):
        return "It put an AI piece in the subject, where one can't go."
    if found := piece_problems(body):
        return found[0]
    if "{{" in re.sub(r"\{\{\s*[a-zA-Z_]+\s*\}\}", "", PIECE.sub("", f"{subject or ''} {body}")):
        return "It used braces for something that isn't a variable or an AI piece."
    if found := _BRACKET.search(f"{subject or ''} {body}"):
        return f"It left a gap to fill by hand: {found.group(0)}."
    if channel == "linkedin_connect" and len(body) > LIMITS["linkedin_connect_max_chars"]:
        return f"A connection note can be {LIMITS['linkedin_connect_max_chars']} characters at most; this is {len(body)}."
    if len(body.split()) > LIMITS["body_max_words"] * 2 or len(subject or "") > LIMITS["subject_max_chars"] * 2:
        return "It came back far longer than a template should be."
    return None


async def finish(session: AsyncSession, run: StudioRunRecord, *, status: str, output: dict[str, Any] | None, error: str | None, now: datetime, partial: bool = False) -> None:
    """End the run and take in its template, once. One that fails the check is kept as failed, with why."""
    run.status, run.ended_at, run.error = status, now, error
    row = await _row_of(session, run)
    if row is None or row.status != WRITING:
        return
    found = (output or {}).get("template") if isinstance((output or {}).get("template"), dict) else output or {}
    subject = None if row.in_thread or row.channel != "email" else _text(found.get("subject"))
    body = _text(found.get("body"))
    row.updated_at = now
    said = _text(found.get("note")) or _text(found.get("reason"))
    if said and not body and not error:
        # It answered, and the answer is that it can't write this yet: not a failure, something for the rep to add to.
        row.status, row.note = DECLINED, needs(said)
        return
    why = error or check(row.channel, subject, body)
    if why:
        row.status, row.note = FAILED, why
        return
    # What it says beside a template it did write (what it left out and why) is kept for the rep to read.
    row.status, row.subject, row.body, row.note = WRITTEN, subject, body, said


async def note_failure(session: AsyncSession, run: StudioRunRecord) -> None:
    row = await _row_of(session, run)
    if row is not None and row.status == WRITING:
        row.status, row.note = FAILED, run.error or NO_ANSWER
