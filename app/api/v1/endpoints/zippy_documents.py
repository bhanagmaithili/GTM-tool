"""Documents Zippy drafts, created only when someone clicks Create on Zippy's card.

The rebuilt Zippy proposes a document; this runs the existing generators
(Beacon's MOM and NDA templates, or a document from Zippy's draft) into the
person's Drive folder. A MOM reads the meeting's tl;dv transcript and notes here
on the server instead of having the model copy them, so nothing is cut short.
"""
from __future__ import annotations

import json
from typing import Literal, Optional
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.clients.ai_audit import feature
from app.core.dependencies import CurrentUser, DBSession
from app.models.company import Company
from app.models.meeting import Meeting
from app.services.zippy_docs import generic, mom, nda
from app.services.zippy_docs.storage import persist_generated_document

router = APIRouter(prefix="/zippy/documents", tags=["zippy"])

MAX_TRANSCRIPT = 60_000  # characters; the MOM generator trims what its template can hold


class DocumentRequest(BaseModel):
    kind: Literal["mom", "nda", "doc"]
    title: Optional[str] = Field(None, max_length=200)
    markdown: Optional[str] = Field(None, max_length=60_000)
    client_name: Optional[str] = Field(None, max_length=200)
    meeting_id: Optional[UUID] = None
    format_type: Literal["long", "short"] = "long"
    jurisdiction: Optional[Literal["india", "us", "singapore"]] = None
    receiving_party: Optional[str] = Field(None, max_length=300)
    disclosing_party: Optional[str] = Field(None, max_length=300)
    mutual: Optional[bool] = None
    purpose: Optional[str] = Field(None, max_length=1000)
    term_years: Optional[int] = Field(None, ge=1, le=20)
    effective_date: Optional[str] = Field(None, max_length=40)
    governing_city: Optional[str] = Field(None, max_length=100)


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


async def _mom(session, body: DocumentRequest) -> mom.MOMInput:
    meeting = await session.get(Meeting, body.meeting_id) if body.meeting_id else None
    if meeting is None:
        raise HTTPException(status_code=404, detail="That meeting doesn't exist.")
    company = await session.get(Company, meeting.company_id) if meeting.company_id else None
    attendees = [a.get("name") or a.get("email") for a in (meeting.attendees or []) if isinstance(a, dict) and (a.get("name") or a.get("email"))]
    notes = "\n\n".join(part for part in [meeting.raw_notes, getattr(meeting, "ai_summary", None), getattr(meeting, "next_steps", None)] if part)
    transcript = _transcript(meeting)
    if not transcript and not notes:
        raise HTTPException(status_code=422, detail="This meeting has no transcript or notes yet, so there's nothing to write minutes from.")
    return mom.MOMInput(
        client_name=body.client_name or (company.name if company else meeting.title), attendees=attendees or None, transcript=transcript,
        meeting_date=meeting.scheduled_at.date().isoformat() if meeting.scheduled_at else None, context_notes=notes or None,
        format_type=body.format_type,
    )  # fmt: skip


@router.post("/create")
async def create_document(body: DocumentRequest, session: DBSession, current_user: CurrentUser) -> dict:
    """Create the document in the person's Drive folder and return its links."""
    user_id = str(current_user.id)
    with feature(f"zippy.document.{body.kind}"):
        if body.kind == "doc":
            if not (body.title and body.markdown):
                raise HTTPException(status_code=422, detail="A document needs a title and its text.")
            doc = await generic.generate(generic.GenericDocInput(title=body.title, markdown=body.markdown, client_name=body.client_name), user_id=user_id)
        elif body.kind == "mom":
            doc = await mom.generate(await _mom(session, body), user_id=user_id)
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
