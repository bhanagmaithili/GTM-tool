from __future__ import annotations

import uuid

from pydantic import BaseModel, Field

from gtm.platform.picklists import PicklistOption
from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime


class CallOptions(BaseModel):
    """Everything the call screen and the touch loggers offer, as the workspace configured it."""

    outcomes: list[PicklistOption]
    dispositions: list[PicklistOption] = Field(description="Flags: positive, negative, no_contact, spoke, callback, follow_up, books_meeting.")
    note_chips: list[PicklistOption]
    next_steps: list[PicklistOption] = Field(description="A deal's suggested next step per disposition (value = the disposition).")
    linkedin_outcomes: list[PicklistOption]
    email_outcomes: list[PicklistOption]
    whatsapp_outcomes: list[PicklistOption]


class Recording(BaseModel):
    """A call recorded in the browser: transcribed by Whisper, then classified by Claude."""

    id: uuid.UUID
    status: str = Field(description="uploaded, transcribing, classifying, ready or failed")
    created_at: UtcDatetime
    created_by: PersonRef | None
    prospect_id: uuid.UUID | None
    deal_id: uuid.UUID | None
    duration_seconds: int | None
    transcript: str | None
    ai_disposition: str | None
    ai_confidence: float | None
    ai_summary: str | None
    failure_reason: str | None
    mine: bool = Field(description="You recorded it, so you may correct the transcript or delete it.")


class CallRef(BaseModel):
    id: uuid.UUID
    name: str


class CallEntry(BaseModel):
    """One logged call, by hand or from Aircall."""

    id: uuid.UUID
    at: UtcDatetime
    actor: PersonRef | None
    actor_name: str | None = Field(description="Who made the call when it isn't a teammate record (an Aircall user).")
    prospect: CallRef | None
    deal: CallRef | None
    outcome: str | None
    disposition: str | None
    notes: str | None
    summary: str | None
    follow_up_at: UtcDatetime | None
    duration_seconds: int | None
    source: str | None
    recording_url: str | None = Field(description="Aircall's recording, when the call came from Aircall.")
    recording: Recording | None


class CallStats(BaseModel):
    total: int
    connected: int
    last_at: UtcDatetime | None


class CallLog(BaseModel):
    items: list[CallEntry]
    unlinked_recordings: list[Recording] = Field(description="Recordings no logged call points to, e.g. recorded but never saved.")
    stats: CallStats


class BriefEmail(BaseModel):
    subject: str
    sent_at: UtcDatetime
    snippet: str | None
    opened: bool
    clicked: bool


class BriefSignal(BaseModel):
    type: str | None
    title: str | None
    summary: str | None
    url: str | None
    at: UtcDatetime | None


class Objection(BaseModel):
    objection: str
    response: str


class BriefCampaign(BaseModel):
    """Where their outreach stands, from every touch we've logged."""

    step: int | None = Field(description="The furthest campaign step they've had, counted from 0.")
    emails_sent: int
    last_subject: str | None
    linkedin_status: str | None


class BriefReply(BaseModel):
    at: str | None
    category: str | None
    summary: str | None


class CallBrief(BaseModel):
    """What to know before dialling, assembled from the CRM alone so it's instant."""

    industry: str | None
    employees: int | None
    outreach_lane: str | None
    account_summary: str | None = Field(default=None, description="What the account does, from its description (else its outbound summary). Nothing is generated.")
    account_angle: str | None = Field(default=None, description="The angle written on the account (Beacon angle, else its thesis). Nothing is generated.")
    last_email: BriefEmail | None
    signals: list[BriefSignal]
    talking_points: list[str]
    talking_points_generic: bool = Field(description="The prospect has no talking points of their own; these are the persona's.")
    objections: list[Objection]
    linkedin_message: str | None = Field(description="The AI LinkedIn message drafted for this prospect, to copy.")
    first_email_subject: str | None
    first_email_snippet: str | None
    buying_role: str | None
    why_this_person: str | None
    evidence_url: str | None
    campaign: BriefCampaign
    last_reply: BriefReply | None
    last_call_summary: str | None = Field(description="The AI summary of their latest recorded call.")
