"""Documents Zippy drafts, created only when someone clicks Create on Zippy's card.

The rebuilt Zippy proposes a document; this runs the existing generators into the
person's Drive folder: Beacon's MOM, NDA, business proposal, ROI analysis, PoC
kickoff and PoC demo deck templates, or a document from Zippy's own draft. The
meeting transcript and the deal's latest emails are read here on the server
instead of having the model copy them, so nothing is cut short.
"""
from __future__ import annotations

import json
from dataclasses import fields
from typing import Any, Literal, NamedTuple, Optional
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.clients.ai_audit import feature
from app.core.dependencies import CurrentUser, DBSession
from app.models.activity import Activity
from app.models.company import Company
from app.models.deal import Deal
from app.models.meeting import Meeting
from app.services.task_signals import ACTIVITIES
from app.services.zippy_docs import generic, mom, nda, poc_kickoff, poc_ppt, proposal, roi
from app.services.zippy_docs.storage import persist_generated_document
from gtm.modules.assistant.service import limits
from gtm.modules.mailboxes import privacy
from gtm.platform.ai import spent_this_month

router = APIRouter(prefix="/zippy/documents", tags=["zippy"])

MAX_TRANSCRIPT = 60_000  # characters; the MOM generator trims what its template can hold
MAX_EMAILS = 30_000  # characters of the deal's latest emails, newest first
TEMPLATES = {"proposal": "business proposal", "roi": "ROI analysis", "poc_kickoff": "PoC kickoff", "poc_deck": "PoC demo deck"}
# The ROI survey's questions, as the template names them: q1_reason … q14_new_headcount.
ROI_ANSWERS = frozenset(f.name for f in fields(roi.ROIInput) if f.name[:1] == "q" and f.name[1:2].isdigit())


class DocumentRequest(BaseModel):
    kind: Literal["mom", "nda", "doc", "proposal", "roi", "poc_kickoff", "poc_deck"]
    title: Optional[str] = Field(None, max_length=200)
    markdown: Optional[str] = Field(None, max_length=60_000)
    client_name: Optional[str] = Field(None, max_length=200)
    meeting_id: Optional[UUID] = None
    deal_id: Optional[UUID] = None
    format_type: Literal["long", "short"] = "long"
    jurisdiction: Optional[Literal["india", "us", "singapore"]] = None
    receiving_party: Optional[str] = Field(None, max_length=300)
    disclosing_party: Optional[str] = Field(None, max_length=300)
    mutual: Optional[bool] = None
    purpose: Optional[str] = Field(None, max_length=1000)
    term_years: Optional[int] = Field(None, ge=1, le=20)
    effective_date: Optional[str] = Field(None, max_length=40)
    governing_city: Optional[str] = Field(None, max_length=100)
    variant: Literal["main", "lite"] = "main"
    use_cases: list[str] = Field(default_factory=list, max_length=12)
    platform: Optional[str] = Field(None, max_length=120)
    client_description: Optional[str] = Field(None, max_length=2000)
    annual_platform_fee: Optional[str] = Field(None, max_length=60)
    per_client_fee: Optional[str] = Field(None, max_length=60)
    implementations_per_year: Optional[str] = Field(None, max_length=60)
    extra_context: Optional[str] = Field(None, max_length=8000)
    roi_answers: dict[str, str] = Field(default_factory=dict)


def _transcript(meeting: Meeting) -> Optional[str]:
    raw = meeting.research_data if isinstance(meeting.research_data, dict) else {}
    tldv = raw.get("tldv") if isinstance(raw.get("tldv"), dict) else {}
    value = tldv.get("transcript")
    if isinstance(value, list):
        value = "\n".join(
            f"{item.get('speaker') or ''}: {item.get('text') or ''}".strip(": ") if isinstance(item, dict) else str(item) for item in value
        )
    text = value if isinstance(value, str) else (json.dumps(value) if value else None)
    return text[:MAX_TRANSCRIPT] if text else None


def _notes(meeting: Optional[Meeting]) -> str:
    return "\n\n".join(part for part in [meeting.raw_notes, meeting.ai_summary, meeting.next_steps] if part) if meeting else ""


async def _mom(session, body: DocumentRequest, user: Any = None) -> mom.MOMInput:
    meeting = await session.get(Meeting, body.meeting_id) if body.meeting_id else None
    # Only the people in a meeting see it, unless it's clearly an account's (gtm.modules.mailboxes.privacy).
    if meeting is not None and user is not None and not privacy.sees_meeting(
        await privacy.viewer(session, user.id), meeting, await privacy.mapped_meetings(session, [meeting.id])
    ):
        meeting = None
    if meeting is None:
        raise HTTPException(status_code=404, detail="That meeting doesn't exist.")
    company = await session.get(Company, meeting.company_id) if meeting.company_id else None
    attendees = [a.get("name") or a.get("email") for a in (meeting.attendees or []) if isinstance(a, dict) and (a.get("name") or a.get("email"))]
    notes = _notes(meeting)
    transcript = _transcript(meeting)
    if not transcript and not notes:
        raise HTTPException(status_code=422, detail="This meeting has no transcript or notes yet, so there's nothing to write minutes from.")
    return mom.MOMInput(
        client_name=body.client_name or (company.name if company else meeting.title), attendees=attendees or None, transcript=transcript,
        meeting_date=meeting.scheduled_at.date().isoformat() if meeting.scheduled_at else None, context_notes=notes or None,
        format_type=body.format_type,
    )  # fmt: skip


class DealContext(NamedTuple):
    client: str
    domain: str
    emails: str
    meeting: Optional[Meeting]


async def deal_context(session, body: DocumentRequest, user: Any = None) -> DealContext:
    """What a template is filled from: the account, the deal's latest emails, and its latest meeting with a transcript or notes,
    the mapped ones plus, for the person asking, the ones they're on."""
    deal = await session.get(Deal, body.deal_id) if body.deal_id else None
    if deal is None:
        raise HTTPException(status_code=422, detail=f"A {TEMPLATES[body.kind]} is filled from a deal: create it from the deal's page.")
    company = await session.get(Company, deal.company_id) if deal.company_id else None
    # Unmapped emails and meetings only reach the person asking if they're on them; without one, only mapped ones
    # (gtm.modules.mailboxes.privacy).
    viewer = (
        await privacy.viewer(session, user.id) if user is not None else await privacy.for_record(session, deal.assigned_to_id, deal.sdr_id)
    )
    emails = (await session.scalars(
        select(Activity).where(Activity.deal_id == deal.id, Activity.type == "email", privacy.emails_seen(ACTIVITIES, viewer))
        .order_by(Activity.created_at.desc()).limit(12)
    )).all()  # fmt: skip
    thread = "\n\n---\n\n".join(f"Subject: {a.email_subject or ''}\nFrom: {a.email_from or ''}\n\n{a.content or ''}".strip() for a in emails)
    meeting = await session.get(Meeting, body.meeting_id) if body.meeting_id else None
    if meeting is not None and not privacy.sees_meeting(viewer, meeting, await privacy.mapped_meetings(session, [meeting.id])):
        meeting = None
    if meeting is None:
        recent = (await session.scalars(
            select(Meeting).where(Meeting.deal_id == deal.id, privacy.meetings_seen(Meeting, viewer)).order_by(Meeting.scheduled_at.desc().nulls_last()).limit(6)
        )).all()  # fmt: skip
        meeting = next((m for m in recent if _transcript(m) or _notes(m)), None)
    return DealContext(body.client_name or (company.name if company else deal.name), (company.domain if company else None) or "", thread[:MAX_EMAILS], meeting)


async def template(session, body: DocumentRequest, user: Any) -> Any:
    """Fill one of Beacon's templates from the deal, as the person who asked."""
    deal = await deal_context(session, body, user)
    met, user_id = deal.meeting, str(user.id)
    date = met.scheduled_at.date().isoformat() if met and met.scheduled_at else None
    if body.kind == "proposal":
        data = proposal.ProposalInput(
            client_name=deal.client, variant=body.variant, email_thread_content=deal.emails, transcript=(_transcript(met) if met else None) or _notes(met),
            prepared_by=user.name or "", prepared_by_email=user.email or "", platform=body.platform or "", domain=deal.domain,
            client_description=body.client_description or "", use_cases=list(body.use_cases), annual_platform_fee=body.annual_platform_fee or "",
            per_client_fee=body.per_client_fee or "", implementations_per_year=body.implementations_per_year or "",
        )  # fmt: skip
        return await proposal.generate(data, user_id=user_id)
    if body.kind == "roi":
        answers = {key: value for key, value in body.roi_answers.items() if key in ROI_ANSWERS and value and value.strip()}
        if not answers:
            raise HTTPException(status_code=422, detail="An ROI analysis needs the client's survey answers. Get the ROI form back from them, then try again.")
        return await roi.generate(roi.ROIInput(client_name=deal.client, prepared_by=user.name or "Beacon", **answers), user_id=user_id)
    context = "\n\n".join(part for part in [body.extra_context, _notes(met)] if part)
    if not (deal.emails or context):
        raise HTTPException(status_code=422, detail="This deal has no emails or meeting notes yet, so there's nothing to build it from. Add what was agreed, then try again.")
    if body.kind == "poc_kickoff":
        data = poc_kickoff.PoCKickoffInput(client_name=deal.client, email_thread_content=deal.emails, meeting_date=date, prepared_by=user.name, extra_context=context or None)
        return await poc_kickoff.generate(data, user_id=user_id)
    data = poc_ppt.PoCPPTInput(client_name=deal.client, email_thread_content=deal.emails, poc_kickoff_content=context, meeting_date=date, prepared_by=user.name)
    return await poc_ppt.generate(data, user_id=user_id)


async def _within_allowance(session, user: Any) -> None:
    """Every kind but Zippy's own draft is written by Claude and counts toward the person's monthly Zippy limit, as answers do."""
    limit, _ = await limits(session)
    if limit is None:
        return
    spent = await spent_this_month(session, user.id, "zippy")
    if spent >= limit:
        raise HTTPException(
            status_code=429,
            detail=f"You've used ${spent:.2f} of your ${limit:.2f} Zippy allowance this month. An admin can raise it in Settings → AI usage.",
        )


@router.post("/create")
async def create_document(body: DocumentRequest, session: DBSession, current_user: CurrentUser) -> dict:
    """Create the document in the person's Drive folder and return its links."""
    if body.kind != "doc":
        await _within_allowance(session, current_user)
    user_id = str(current_user.id)
    with feature(f"zippy.document.{body.kind}"):
        if body.kind == "doc":
            if not (body.title and body.markdown):
                raise HTTPException(status_code=422, detail="A document needs a title and its text.")
            doc = await generic.generate(generic.GenericDocInput(title=body.title, markdown=body.markdown, client_name=body.client_name), user_id=user_id)
        elif body.kind == "mom":
            doc = await mom.generate(await _mom(session, body, current_user), user_id=user_id)
        elif body.kind in TEMPLATES:
            doc = await template(session, body, current_user)
        else:
            if not body.jurisdiction:
                raise HTTPException(status_code=422, detail="Say which NDA: India, US or Singapore.")
            data = nda.NDAInput(
                jurisdiction=body.jurisdiction, receiving_party=body.receiving_party, disclosing_party=body.disclosing_party, mutual=body.mutual,
                purpose=body.purpose, term_years=body.term_years, effective_date=body.effective_date, governing_city=body.governing_city,
            )  # fmt: skip
            doc = await nda.generate(data, user_id=user_id)
    await persist_generated_document(doc, user_id=current_user.id)
    return {"name": doc.filename, "drive_url": doc.drive_url or None, "drive_file_id": doc.drive_file_id or None, "url": doc.url or None, "summary": doc.summary}
