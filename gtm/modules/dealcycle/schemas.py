from __future__ import annotations

import uuid

from typing import Any

from pydantic import BaseModel, Field

from gtm.modules.engagement.schemas import EngagementBrief
from gtm.modules.outreach.schemas import MessageCheck, SendingFrom
from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime


class CycleAttachment(BaseModel):
    name: str
    url: str
    reason: str | None = None
    document_id: str | None = Field(default=None, description="Set for a file from the deal's files.")


class EmailProof(BaseModel):
    """The email that did a deal-cycle item's job, opened from the deal's Emails tab."""

    activity_id: uuid.UUID
    subject: str | None
    at: UtcDatetime


class CycleCard(BaseModel):
    """One thing on the Deal cycle tab: a message, an invite or a document."""

    sending_from: SendingFrom | None = Field(None, description="For an email: where it goes from. Always the sender's own mailbox.")
    message_check: MessageCheck | None = Field(None, description="How the words read, while they can still change.")
    id: uuid.UUID
    type: str = Field(description="email, invite, doc or roi_model")
    deal_id: uuid.UUID
    deal_name: str
    stage: str
    stage_label: str
    account: str | None
    account_id: uuid.UUID | None = Field(None, description="The deal's account, for Mark not fit.")
    why: str | None
    prompt_key: str
    prompt_title: str
    prompt_version: int | None
    status: str
    sender: PersonRef | None
    to: list[str] = []
    cc: list[str] = []
    subject: str | None = None
    body: str | None = None
    edited: bool = False
    attachments: list[CycleAttachment] = []
    ae_checklist: list[str] = []
    flags: list[str] = []
    invite: dict[str, Any] | None = None
    url: str | None = None
    error: str | None = None
    rewriting: bool = False
    send_after: UtcDatetime | None = Field(None, description="Approved with Send later: it goes at this time or after.")
    pricing_required: bool = False
    pricing_approved: bool = False
    pricing_first_approved: bool = False
    pricing_waiting_on: str | None = None
    can_approve_pricing: bool = False
    can_act: bool = False
    acknowledge_only: bool = Field(False, description="Spec 52: your SDR sends this and you're copied. Read it, then Acknowledged.")
    copied_note: str | None = Field(None, description='"<SDR> sends this; you\'re copied", on an acknowledge-only card.')
    acknowledged_by: str | None = Field(None, description="Who acknowledged it (the deal's AE), shown on the SDR's card.")
    acknowledged_at: UtcDatetime | None = None
    cleared_by: EmailProof | None = Field(None, description="Status sent_gmail: the email from the rep's own mailbox that did it. Reopen puts it back.")
    resolved_note: str | None = Field(None, description="Status resolved: why it cleared itself, e.g. \"Ada emailed Dana on 6 Nov\". Reopen puts it back.")
    created_at: UtcDatetime


class CyclePage(BaseModel):
    rep: PersonRef | None
    can_choose_rep: bool
    cards: list[CycleCard]
    sent: list[CycleCard]
    count: int


class CycleCount(BaseModel):
    count: int
    to_acknowledge: int = Field(0, description="Your SDR's drafts you're copied on and haven't acknowledged (spec 52). Not in count, which is what you can act on.")


class CommitmentView(BaseModel):
    id: uuid.UUID
    owner_side: str
    owner: str | None
    text: str
    due_at: UtcDatetime | None
    status: str
    overdue: bool
    source: str | None
    done_by: EmailProof | None = Field(None, description="The email that kept it, when an email did.")


class MeetingView(BaseModel):
    meeting_id: uuid.UUID
    title: str | None
    scheduled_at: UtcDatetime
    notes_state: str
    notes_source: str | None
    notes_url: str | None
    can_add_notes: bool


class SuggestedUpdate(BaseModel):
    id: str
    field: str
    value: Any = None
    reason: str | None = None
    status: str


class DealCycleView(BaseModel):
    deal_id: uuid.UUID
    watch_flags: list[str]
    note: dict[str, Any] | None
    note_at: UtcDatetime | None
    brief: str | None
    highlights: str | None
    attendees: list[dict[str, Any]] = []
    brief_at: UtcDatetime | None
    assessment: dict[str, Any] | None
    assessed_at: UtcDatetime | None
    suggested_updates: list[SuggestedUpdate]
    prep: dict[str, Any] | None
    answers: list[dict[str, Any]]
    alerts: list[dict[str, Any]]
    commitments: list[CommitmentView]
    meetings: list[MeetingView]
    qualified_status: str | None
    qualified_due_at: UtcDatetime | None
    qualified_reason: str | None
    loss_review: str | None
    loss_review_confirmed_at: UtcDatetime | None
    open_cards: int
    refreshing: bool
    can_refresh: bool
    studio_ready: bool


class QualifiedDecision(BaseModel):
    qualified: bool
    reason: str | None = Field(default=None, max_length=2000)
    stage: str | None = None


class PastedNotes(BaseModel):
    text: str | None = Field(default=None, max_length=200_000)
    audio_id: uuid.UUID | None = None


class CommitmentChange(BaseModel):
    status: str


class LossReview(BaseModel):
    text: str = Field(min_length=1, max_length=20_000)


class MyMeeting(BaseModel):
    meeting_id: uuid.UUID
    deal_id: uuid.UUID
    deal_name: str
    title: str | None
    scheduled_at: UtcDatetime
    highlights: str | None
    brief_ready: bool


class MyMissingNotes(BaseModel):
    meeting_id: uuid.UUID
    deal_id: uuid.UUID
    deal_name: str
    title: str | None
    scheduled_at: UtcDatetime


class MyDecision(BaseModel):
    deal_id: uuid.UUID
    deal_name: str
    due_at: UtcDatetime | None
    overdue: bool


class MyDeal(BaseModel):
    deal_id: uuid.UUID
    deal_name: str
    engagement: EngagementBrief
    next_action: str | None


class MyMeddpicc(BaseModel):
    deal_id: uuid.UUID
    deal_name: str
    stage_label: str
    happened: str = Field(description='The stage whose MEDDPICC it\'s behind: "Moved to POC WIP".')
    at: UtcDatetime = Field(description="When it moved there.")
    looked_at: UtcDatetime | None = Field(description="When its MEDDPICC was last updated, if ever.")
    gaps: list[str] = Field(description='What the stage asks that it doesn\'t have: "Champion: Validated needed, you have Identified".')


class MyMoveAsk(BaseModel):
    """A deal whose demo was held while it's still in Demo scheduled: My day asks its AE to move it (P1 "MEDDPICC nudges", 5 Nov)."""

    deal_id: uuid.UUID
    deal_name: str
    meeting_id: uuid.UUID = Field(description="The held meeting; Not yet puts the ask away for it.")
    held_at: UtcDatetime = Field(description="When it was held (its start).")
    stage: str
    stage_label: str
    to_stage: str
    to_stage_label: str


class MyDealCycle(BaseModel):
    briefs: list[MyMeeting]
    missing_notes: list[MyMissingNotes]
    decisions: list[MyDecision]
    deals: list[MyDeal]
    meddpicc: list[MyMeddpicc]
    to_move: list[MyMoveAsk] = Field(default_factory=list)


class ReviewDeal(BaseModel):
    deal_id: uuid.UUID
    deal_name: str
    stage_label: str
    owner: PersonRef | None
    engagement: EngagementBrief
    flags: list[str]
    note: dict[str, Any] | None
    last_activity_at: UtcDatetime | None
    update_asked_at: UtcDatetime | None
    update_answered_at: UtcDatetime | None
    update_answer: str | None


class ReviewItem(BaseModel):
    deal_id: uuid.UUID
    deal_name: str
    owner: PersonRef | None
    text: str
    since: UtcDatetime | None
    days: int


class DayReview(BaseModel):
    deals: list[ReviewDeal]
    escalations: list[ReviewItem]
    commitments: list[ReviewItem]
    decisions: list[ReviewItem]
    drafts: list[ReviewItem]
    # Live deals nobody owns, and who Set owner offers (spec 45.2).
    no_owner: list[ReviewItem] = []
    owner_choices: list[PersonRef] = []


class OwnerChoice(BaseModel):
    user_id: uuid.UUID


class CycleSettings(BaseModel):
    can_edit: bool
    ladder: list[int]
    john_email: str | None
    rakesh_email: str | None
    pricing_approvers: list[str]
    document_editors: list[str]
    clear_on_activity: bool = Field(False, description="Cards clear themselves when the rep acts on the deal. Off until an admin turns it on.")
    ownership_flag_on: bool = Field(False, description="The morning bell and task to the Head of Sales about accounts and deals that need an owner. Off until an admin turns it on.")


class CycleSettingsChange(BaseModel):
    ladder: list[int] = Field(min_length=5, max_length=5)
    john_email: str | None = Field(default=None, max_length=320)
    rakesh_email: str | None = Field(default=None, max_length=320)
    pricing_approvers: list[str] = Field(default_factory=list, max_length=10)
    document_editors: list[str] = Field(default_factory=list, max_length=20)
    clear_on_activity: bool | None = Field(default=None, description="Leave out to keep the setting as it is.")
    ownership_flag_on: bool | None = Field(default=None, description="Leave out to keep the setting as it is.")


