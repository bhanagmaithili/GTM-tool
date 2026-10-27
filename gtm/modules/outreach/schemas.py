from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field

from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime


class SequenceStep(BaseModel):
    id: uuid.UUID
    order: int
    type: str
    delay_minutes: int = Field(description="Minutes after the previous step is done (after enrolling, for step 1).")
    send_via: str | None = Field(description="Email steps: personal (the rep sends it) or instantly.")
    instantly_campaign_id: str | None
    linkedin_category: str | None = Field(description="LinkedIn steps: dm, follow_up or inmail.")


class SequenceSummary(BaseModel):
    id: uuid.UUID
    name: str
    shared: bool
    owner: PersonRef | None
    step_count: int
    channels: list[str] = Field(description="Each step's channel, in order.")
    active_enrollments: int
    total_enrollments: int
    can_edit: bool
    updated_at: UtcDatetime


class SequenceDetail(SequenceSummary):
    steps: list[SequenceStep]


class EnrollmentStep(BaseModel):
    number: int = Field(description="1-based, as reps count steps.")
    type: str
    linkedin_category: str | None
    send_via: str | None
    delay_minutes: int
    state: Literal["done", "due", "overdue", "upcoming", "skipped"]
    task_id: uuid.UUID | None
    due_at: UtcDatetime | None
    completed_at: UtcDatetime | None
    assignee: PersonRef | None


class SequenceRef(BaseModel):
    id: uuid.UUID
    name: str


class Enrollment(BaseModel):
    id: uuid.UUID
    sequence: SequenceRef
    status: str = Field(description="active, completed, removed (taken out) or stopped (a terminal outcome)")
    current_step: int
    total_steps: int
    enrolled_at: UtcDatetime
    completed_at: UtcDatetime | None
    enrolled_by: PersonRef | None
    steps: list[EnrollmentStep]


class AiStep(BaseModel):
    id: uuid.UUID | None = Field(description="None for a legacy three-email draft with no step rows.")
    number: int
    channel: str
    subject: str | None
    body: str
    delay_value: int
    delay_unit: str
    status: str


class AiSequence(BaseModel):
    """The per-prospect AI sequence that launches as its own Instantly campaign."""

    id: uuid.UUID
    status: str = Field(description="draft, approved, launched, paused or completed")
    persona: str | None
    generated_at: UtcDatetime | None
    launched_at: UtcDatetime | None
    instantly_campaign_id: str | None
    instantly_campaign_status: str | None
    linkedin_message: str | None
    steps: list[AiStep]


class ManualEmail(BaseModel):
    status: str | None
    last_at: UtcDatetime | None
    count: int


class Engagement(BaseModel):
    emails_sent: int
    email_opens: int
    last_opened_at: UtcDatetime | None
    replies: int
    calls: int
    connected_calls: int
    linkedin_touches: int
    whatsapp_touches: int
    last_touch_at: UtcDatetime | None


class ProspectOutreach(BaseModel):
    enrollment: Enrollment | None = Field(description="The active enrollment, or the latest one.")
    past_enrollments: list[Enrollment]
    ai_sequence: AiSequence | None
    engagement: Engagement
    manual_email: ManualEmail | None
    stop_reason: str | None = Field(description="Why this prospect must not get more outreach (DNC, booked, …), if any.")
    can_edit: bool = Field(description="Owner, SDR or admin: may enroll, launch or change the AI sequence.")
    account_cc_address: str | None = Field(description="CC this on an email from your own mailbox and Zippy logs it on the account.")
