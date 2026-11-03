"""Changes Zippy proposes. None of these writes anything to a record.

Each tool checks the change the way the page would (the stage's rules, the
picklists, that the record exists), saves it as a pending card and tells the
model so. The person applies it with one click on the card, which runs the
same write the page runs; until then nothing has changed.
"""
from __future__ import annotations

import uuid
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field

from gtm.modules.accounts import service as accounts
from gtm.modules.assistant import lookup
from gtm.modules.assistant.models import ActionRecord
from gtm.modules.assistant.toolkit import Tool, ToolContext
from gtm.modules.deals import record
from gtm.modules.deals import stages as deal_stages
from gtm.modules.deals.models import DealRecord
from gtm.modules.meddpicc import readiness
from gtm.modules.meetings import api as meetings
from gtm.modules.prospects import service as prospects
from gtm.platform.errors import BadRequest
from gtm.platform.picklists import options

PENDING = "Shown to the user as a card with Apply. Nothing has changed yet: don't say it's done. Mention it in one line at most."


async def _card(ctx: ToolContext, kind: str, title: str, lines: list[str], payload: dict[str, Any]) -> dict[str, Any]:
    action = ActionRecord(id=uuid.uuid4(), thread_id=ctx.thread_id, user_id=ctx.actor.user_id, kind=kind, payload={**payload, "card_title": title})
    ctx.session.add(action)
    await ctx.session.flush()
    card = {"id": str(action.id), "kind": kind, "title": title, "lines": [line for line in lines if line], "payload": payload, "status": "pending"}
    ctx.cards.append(card)
    return {"card": card["id"], "status": PENDING}


async def _values(ctx: ToolContext, entity: str, field: str) -> dict[str, str]:
    return {option.value: option.label for option in await options(ctx.session, entity, field)}


def _pick(value: str | None, allowed: dict[str, str], what: str) -> str | None:
    if value is None:
        return None
    for key, label in allowed.items():
        if value.strip().lower() in {key.lower(), label.lower()}:
            return key
    raise BadRequest(f"“{value}” isn't a {what}. Use one of: {', '.join(allowed.values())}.")


def _day(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return date.fromisoformat(value[:10]).isoformat()
    except ValueError as error:
        raise BadRequest(f"“{value}” isn't a date: use YYYY-MM-DD.") from error


Related = Literal["deal", "prospect", "account"]
ENTITY_TYPES = {"deal": "deal", "prospect": "contact", "account": "company"}


async def _label(ctx: ToolContext, kind: str, record_id: uuid.UUID) -> str:
    if kind == "deal":
        return (await record.get_deal(ctx.session, record_id)).name
    if kind == "prospect":
        return (await prospects.get_prospect(ctx.session, record_id)).name
    return (await accounts.get_account(ctx.session, record_id)).name


class TaskParams(BaseModel):
    title: str = Field(min_length=3, max_length=200, description="What to do, starting with a verb.")
    record_type: Related
    record_id: uuid.UUID
    due: str | None = Field(None, description="YYYY-MM-DD.")
    priority: Literal["low", "medium", "high"] = "medium"
    assignee: str | None = Field(None, description="A teammate's name; empty means the person asking.")
    notes: str | None = Field(None, max_length=2000)


async def propose_task(ctx: ToolContext, p: TaskParams) -> dict[str, Any]:
    label = await _label(ctx, p.record_type, p.record_id)
    assignee = await lookup.person(ctx.session, ctx.actor.user_id, p.assignee) if p.assignee else None
    due = _day(p.due)
    payload = {"entity_type": ENTITY_TYPES[p.record_type], "entity_id": str(p.record_id), "title": p.title, "description": p.notes,
               "priority": p.priority, "due_at": f"{due}T09:00:00" if due else None, "assigned_to_id": str(assignee) if assignee else None}  # fmt: skip
    ctx.ref(p.record_type, p.record_id, label)
    return await _card(ctx, "task", p.title, [f"On {label}", f"Due {due}" if due else "", f"Priority {p.priority}"], payload)


class Evidence(BaseModel):
    dimension: Literal["metrics", "economic_buyer", "decision_criteria", "decision_process", "paper_process", "identify_pain", "champion", "competition", "compelling_event", "budget"]
    notes: str = Field(min_length=5, max_length=1500, description="What was learned, from what source.")
    level: int | None = Field(None, ge=1, le=3, description="1 Identified, 2 Validated, 3 Confirmed; only to raise it.")


class DealParams(BaseModel):
    deal_id: uuid.UUID
    stage: str | None = Field(None, description="Move to this stage (name or id).")
    close_reason: str | None = Field(None, description="Required by some closed stages; a close-reason value.")
    close_reason_detail: str | None = None
    next_step: str | None = Field(None, max_length=500)
    next_step_due: str | None = Field(None, description="YYYY-MM-DD.")
    close_date: str | None = Field(None, description="The deal's close date, YYYY-MM-DD.")
    value: float | None = Field(None, ge=0)
    first_year_acv: float | None = Field(None, ge=0, description="What the deal's first year is worth, when the stage asks for it (Closed Won): ask the user.")
    use_cases: list[str] = Field(default_factory=list, description="Use-case values, when the stage asks for them.")
    evidence: list[Evidence] = Field(default_factory=list, description="MEDDPICC evidence to record.")


async def propose_deal_update(ctx: ToolContext, p: DealParams) -> dict[str, Any]:
    deal = await record.get_deal(ctx.session, p.deal_id)
    settings = await deal_stages.load(ctx.session)
    lines: list[str] = []
    payload: dict[str, Any] = {"deal_id": str(deal.id), "deal_name": deal.name, "account_id": str(deal.account.id) if deal.account else None}
    if p.stage:
        (stage,) = await lookup.stages(ctx.session, [p.stage])
        rules = {o.value: o.flags for o in await options(ctx.session, "deal", "stage_rules")}.get(stage, {})
        reason = _pick(p.close_reason, await _values(ctx, "deal", "close_reason"), "close reason")
        if (rules.get("requires_close_reason") or stage in ("closed_lost", "not_a_fit", "cold")) and not reason:
            raise BadRequest(f"Moving to {settings.label(stage)} needs a close reason: ask the user which.")
        cases = [_pick(case, await _values(ctx, "deal", "use_case"), "use case") for case in p.use_cases]
        if rules.get("requires_use_case") and not (deal.use_case or cases):
            raise BadRequest(f"{settings.label(stage)} needs a use case: ask the user which.")
        if rules.get("requires_value") and not (deal.value or p.value):
            raise BadRequest(f"{settings.label(stage)} needs a value on the deal: ask the user what it's worth.")
        if rules.get("requires_first_year_acv") and deal.first_year_acv is None and p.first_year_acv is None:
            raise BadRequest(f"{settings.label(stage)} needs the deal's first-year ACV (what its first year is worth): ask the user.")
        if p.first_year_acv is not None and deal.value is None and p.value is None:
            raise BadRequest("The deal has no value yet: ask the user for it too, since its first-year ACV can't be more than that.")
        if p.first_year_acv is not None and p.first_year_acv > (p.value if p.value is not None else deal.value or 0):
            raise BadRequest("The first-year ACV can't be more than the deal's value: check both with the user.")
        stored = await ctx.session.get(DealRecord, deal.id)
        if short := readiness.shortfalls(stored.qualification if stored else None, await readiness.load(ctx.session), deal.stage, stage):
            raise BadRequest(f"{settings.label(stage)} needs more MEDDPICC first: {'; '.join(item.problem() for item in short)}. Don't move it: tell the user what's short."
                             " They set the levels on the deal's MEDDPICC tab, or ask the Head of Sales from the move dialog. You can still record evidence without a stage.")
        payload.update(stage=stage, stage_label=settings.label(stage), reason=reason, reason_detail=p.close_reason_detail,
                       use_cases=sorted({*deal.use_case, *cases}) if cases else None, first_year_acv=p.first_year_acv)  # fmt: skip
        lines.append(f"Stage: {settings.label(deal.stage)} → {settings.label(stage)}" + (f" ({reason})" if reason else ""))
        if p.first_year_acv is not None:
            lines.append(f"First-year ACV: {p.first_year_acv:,.0f} {deal.currency or 'USD'}")
    changes: dict[str, Any] = {}
    if p.next_step is not None:
        changes["next_step"] = p.next_step
        lines.append(f"Next step: {p.next_step}")
    if p.next_step_due:
        changes["next_step_due_at"] = f"{_day(p.next_step_due)}T09:00:00"
        lines.append(f"Next step due {_day(p.next_step_due)}")
    if p.close_date:
        changes["close_date"] = _day(p.close_date)
        lines.append(f"Close date: {deal.close_date or 'none'} → {_day(p.close_date)}")
    if p.value is not None:
        changes["value"] = p.value
        lines.append(f"Value: {deal.value or 0:,.0f} → {p.value:,.0f} {deal.currency or 'USD'}")
    levels = {d.key: d.level for d in deal.meddpicc.dimensions}
    notes = [{"key": e.dimension, "notes": e.notes, "level": max(e.level or 0, levels.get(e.dimension, 0)), "current": levels.get(e.dimension, 0)}
             for e in p.evidence]  # fmt: skip
    lines += [f"MEDDPICC · {e.dimension.replace('_', ' ').title()}: {e.notes}" for e in p.evidence]
    if not lines:
        raise BadRequest("Nothing to change: include a stage, next step, dates, value or evidence.")
    payload.update(changes=changes, notes=notes)
    ctx.ref("deal", deal.id, deal.name)
    return await _card(ctx, "deal", f"Update {deal.name}", lines, payload)


class NoteParams(BaseModel):
    record_type: Related
    record_id: uuid.UUID
    text: str = Field(min_length=3, max_length=4000)


async def propose_note(ctx: ToolContext, p: NoteParams) -> dict[str, Any]:
    label = await _label(ctx, p.record_type, p.record_id)
    ctx.ref(p.record_type, p.record_id, label)
    payload = {"record_type": p.record_type, "record_id": str(p.record_id), "text": p.text}
    return await _card(ctx, "note", f"Add a note to {label}", [p.text], payload)


class EmailParams(BaseModel):
    to: list[str] = Field(min_length=1, max_length=10, description="Recipient addresses, from the CRM's records.")
    cc: list[str] = Field(default_factory=list, max_length=10)
    subject: str = Field(min_length=2, max_length=200)
    body: str = Field(min_length=10, max_length=6000, description="Plain text, signed as the person asking.")
    deal_id: uuid.UUID | None = None
    prospect_id: uuid.UUID | None = None


async def propose_email(ctx: ToolContext, p: EmailParams) -> dict[str, Any]:
    bad = [address for address in [*p.to, *p.cc] if "@" not in address or " " in address.strip()]
    if bad:
        raise BadRequest(f"Not email addresses: {', '.join(bad)}.")
    payload = {"to": ", ".join(p.to), "cc": ", ".join(p.cc) or None, "subject": p.subject, "body": p.body,
               "deal_id": str(p.deal_id) if p.deal_id else None, "contact_id": str(p.prospect_id) if p.prospect_id else None}  # fmt: skip
    return await _card(ctx, "email", p.subject, [f"To {payload['to']}" + (f" · cc {payload['cc']}" if payload["cc"] else "")], payload)


class ProspectParams(BaseModel):
    prospect_id: uuid.UUID
    status: str | None = Field(None, description="A prospect status value.")
    status_reason: str | None = Field(None, max_length=300)
    follow_up: str | None = Field(None, description="Next follow-up, YYYY-MM-DD.")


async def propose_prospect_update(ctx: ToolContext, p: ProspectParams) -> dict[str, Any]:
    prospect = await prospects.get_prospect(ctx.session, p.prospect_id)
    status = _pick(p.status, await _values(ctx, "prospect", "status"), "prospect status")
    follow = _day(p.follow_up)
    if not status and not follow:
        raise BadRequest("Nothing to change: include a status or a follow-up date.")
    ctx.ref("prospect", prospect.id, prospect.name)
    payload = {"prospect_id": str(prospect.id), "status": status, "status_reason": p.status_reason, "follow_up_at": f"{follow}T09:00:00" if follow else None}
    lines = [f"Status: {prospect.status or 'none'} → {status}" if status else "", f"Follow up on {follow}" if follow else ""]
    return await _card(ctx, "prospect", f"Update {prospect.name}", lines, payload)


class MeetingParams(BaseModel):
    meeting_id: uuid.UUID
    outcome: str | None = Field(None, description="A meeting outcome value (held, no-show, rescheduled, cancelled …).")
    notes: str | None = Field(None, max_length=6000)
    next_steps: str | None = Field(None, max_length=2000)


async def propose_meeting_update(ctx: ToolContext, p: MeetingParams) -> dict[str, Any]:
    meeting = await meetings.get_meeting(p.meeting_id, ctx.session, ctx.actor)
    outcome = _pick(p.outcome, await _values(ctx, "meeting", "outcome"), "meeting outcome")
    if not (outcome or p.notes or p.next_steps):
        raise BadRequest("Nothing to change: include an outcome, notes or next steps.")
    ctx.ref("meeting", meeting.id, meeting.title)
    payload = {"meeting_id": str(meeting.id), "status": outcome, "raw_notes": p.notes, "next_steps": p.next_steps}
    lines = [f"Outcome: {outcome}" if outcome else "", f"Next steps: {p.next_steps}" if p.next_steps else "", "Notes added" if p.notes else ""]
    return await _card(ctx, "meeting", f"Log {meeting.title}", lines, payload)




class DocumentParams(BaseModel):
    kind: Literal["mom", "nda", "proposal", "roi", "poc_kickoff", "poc_deck", "doc"] = Field(
        description="Beacon's templates: mom (minutes of a held meeting, from its transcript and notes), nda, proposal (business "
        "proposal), roi (ROI analysis from the client's survey answers), poc_kickoff and poc_deck (PoC demo deck). proposal, roi, "
        "poc_kickoff and poc_deck are filled from the deal's emails and latest meeting on the server: pass the deal_id. doc: any "
        "other document, from the full text you write."
    )
    title: str | None = Field(None, max_length=200, description="doc: the document's title.")
    markdown: str | None = Field(None, max_length=20000, description="doc: the whole document in Markdown (headings, bullets, tables).")
    meeting_id: uuid.UUID | None = Field(None, description="mom: the meeting. Templates: a meeting other than the deal's latest.")
    deal_id: uuid.UUID | None = Field(None, description="The deal the document is for and filed on.")
    client_name: str | None = Field(None, max_length=200)
    format_type: Literal["long", "short"] = Field("long", description="mom: full minutes or the highlights.")
    jurisdiction: Literal["india", "us", "singapore"] | None = Field(None, description="nda: which template.")
    receiving_party: str | None = None
    disclosing_party: str | None = None
    mutual: bool | None = None
    purpose: str | None = Field(None, max_length=1000)
    term_years: int | None = Field(None, ge=1, le=20)
    variant: Literal["main", "lite"] = Field("main", description="proposal: the full proposal, or the 7-section lite one.")
    use_cases: list[str] = Field(default_factory=list, max_length=12, description="proposal: the use cases, in the client's words.")
    platform: str | None = Field(None, max_length=120, description="proposal: the system they implement for their clients (e.g. Workday).")
    client_description: str | None = Field(None, max_length=2000, description="proposal: who the client is, in a sentence or two.")
    annual_platform_fee: str | None = Field(None, max_length=60, description="proposal: pricing only as agreed with the client; leave out if not.")
    per_client_fee: str | None = Field(None, max_length=60)
    implementations_per_year: str | None = Field(None, max_length=60)
    extra_context: str | None = Field(None, max_length=8000, description="poc_kickoff, poc_deck: scope, success criteria, owners and dates you found.")
    roi_answers: dict[str, str] = Field(default_factory=dict, description="roi: the client's survey answers, keyed q1_reason, "
        "q2_impls_per_year, q3_team_size, q4_ftes_per_impl, q5_duration_range, q6_inception_weeks, q7_solutioning_weeks, q8_config_weeks, "
        "q9_data_migration_weeks, q10_testing_weeks, q11_cutover_weeks, q12_fte_cost_usd, q13_ramp_up, q14_new_headcount.")  # fmt: skip


TEMPLATES = {"proposal": "business proposal", "roi": "ROI analysis", "poc_kickoff": "PoC kickoff", "poc_deck": "PoC demo deck"}
FILE = {"roi": "A Google Sheet", "poc_deck": "Google Slides"}


async def propose_document(ctx: ToolContext, p: DocumentParams) -> dict[str, Any]:
    deal = await record.get_deal(ctx.session, p.deal_id) if p.deal_id else None
    if p.kind == "mom":
        if not p.meeting_id:
            raise BadRequest("Minutes need the meeting: find it with list_meetings or get_deal first.")
        meeting = await meetings.get_meeting(p.meeting_id, ctx.session, ctx.actor)
        title, lines = f"Minutes: {meeting.title}", ["Beacon's MOM template, filled from the meeting's transcript and notes", "Uses Claude: about $0.05–0.20"]
        ctx.ref("meeting", meeting.id, meeting.title)
    elif p.kind == "nda":
        if not p.jurisdiction:
            raise BadRequest("Ask which NDA they need: India, US or Singapore.")
        title = f"NDA ({p.jurisdiction.title()}): {p.receiving_party or p.client_name or 'counterparty'}"
        lines = ["Beacon's NDA template", "Uses Claude: about $0.05–0.15"]
    elif p.kind in TEMPLATES:
        label = TEMPLATES[p.kind]
        if deal is None:
            raise BadRequest(f"A {label} is filled from a deal: find the deal (find_records or list_deals) and pass its deal_id.")
        if p.kind == "roi" and not any(answer.strip() for answer in p.roi_answers.values()):
            raise BadRequest("An ROI analysis needs the client's survey answers: look for their ROI form reply with get_timeline, or ask for it.")
        client = p.client_name or (deal.account.name if deal.account else deal.name)
        title = f"{label[0].upper()}{label[1:]}: {client}"
        lines = [f"Beacon's {label} template, filled from the deal's emails and latest meeting", "Uses Claude: about $0.05–0.25"]
        if p.kind == "proposal":
            lines.insert(1, "The 7-section lite version" if p.variant == "lite" else "The full version")
    else:
        if not (p.title and p.markdown):
            raise BadRequest("Write the document: a title and its full text in markdown.")
        title, lines = p.title, [line.strip("# ").strip() for line in p.markdown.splitlines() if line.strip()][:3] + ["From Zippy's draft: no extra AI cost"]
    payload = p.model_dump(mode="json", exclude_none=True) | ({"deal_name": deal.name} if deal else {})
    lines.insert(0, FILE.get(p.kind, "A Google Doc") + " in your Drive folder" + (f", filed on {deal.name}" if deal else ""))
    if deal:
        ctx.ref("deal", deal.id, deal.name)
    return await _card(ctx, "document", title, lines, payload)


TOOLS = [
    Tool("propose_task", "Propose a task on a deal, prospect or account (the person clicks Apply to create it).", TaskParams, propose_task,
         "Drafting a task", lambda p: "Proposed a task", writes=True),
    Tool("propose_deal_update", "Propose changes to a deal: stage move, next step and its due date, close date, value, use cases, "
         "MEDDPICC evidence. Checks the stage's rules first; the person clicks Apply.", DealParams, propose_deal_update,
         "Drafting a deal update", lambda p: "Proposed a deal update", writes=True),
    Tool("propose_note", "Propose a note on a deal, prospect or account.", NoteParams, propose_note, "Drafting a note",
         lambda p: "Proposed a note", writes=True),
    Tool("propose_email", "Propose an email the person can edit and send from their own Gmail. Use real addresses from the CRM only.",
         EmailParams, propose_email, "Drafting an email", lambda p: "Drafted an email", writes=True),
    Tool("propose_prospect_update", "Propose a prospect's new status (with a reason) or follow-up date.", ProspectParams, propose_prospect_update,
         "Drafting a prospect update", lambda p: "Proposed a prospect update", writes=True),
    Tool("propose_meeting_update", "Propose a meeting's outcome, notes and next steps (after it happened).", MeetingParams, propose_meeting_update,
         "Drafting a meeting log", lambda p: "Proposed a meeting log", writes=True),
    Tool("propose_document", "Propose a document the person creates in Google Drive with one click, from Beacon's templates (minutes, "
         "NDA, business proposal, ROI analysis, PoC kickoff, PoC demo deck) or any other document you write in full. Gather the facts "
         "with your tools first.",
         DocumentParams, propose_document, "Drafting a document", lambda p: "Drafted a document", writes=True),
]
