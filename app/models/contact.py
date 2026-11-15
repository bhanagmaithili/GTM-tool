from datetime import datetime
from typing import Any, Optional
from uuid import UUID, uuid4

from pydantic import field_validator
from sqlalchemy import Column, String, Text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlmodel import Field, SQLModel

from app.core.url_safety import clean_web_url, safe_web_url_or_none

# Manual per-prospect sourcing status (the account-level counterpart is
# ACCOUNT_STATUS_VALUES on companies). Canonical snake_case values stored in the
# DB; human labels + display order live in frontend/src/lib/contactStatus.ts.
# Keep the two in lockstep.
CONTACT_STATUS_VALUES = {
    "cold",
    "in_progress",
    "meeting_booked",
    "meeting_done",
    "in_pipeline",
    "not_the_right_prospect",
    "dnd",
    "reach_out_later",
    "not_interested",
}


class ContactBase(SQLModel):
    first_name: str
    last_name: str
    email: Optional[str] = Field(default=None, index=True)
    email_verified: bool = False
    phone: Optional[str] = Field(default=None, index=True)
    title: Optional[str] = None
    seniority: Optional[str] = None
    linkedin_url: Optional[str] = None
    persona: Optional[str] = Field(default=None, index=True)


class Contact(ContactBase, table=True):
    __tablename__ = "contacts"

    id: Optional[UUID] = Field(default_factory=uuid4, primary_key=True)
    company_id: Optional[UUID] = Field(default=None, foreign_key="companies.id", index=True)
    # Account sourcing enrichment fields
    enriched_at: Optional[datetime] = None
    enrichment_data: Optional[Any] = Field(default=None, sa_column=Column(JSONB))
    # Extra phone numbers beyond the primary `phone` (which remains the dial/
    # search/enrichment number). Shape: [{"number": str, "label": str?}].
    additional_phones: Optional[Any] = Field(default=None, sa_column=Column(JSONB))
    persona_type: Optional[str] = None  # champion | buyer | evaluator | blocker
    assigned_to_id: Optional[UUID] = Field(default=None, foreign_key="users.id", index=True)  # AE
    assigned_rep_email: Optional[str] = None
    sdr_id: Optional[UUID] = Field(default=None, index=True)  # SDR
    sdr_name: Optional[str] = None
    # Set when this prospect's SDR ownership changes (see
    # app/services/sdr_reassignment.py). Read paths that aggregate over the
    # Activity table ignore rows older than this so the incoming SDR starts
    # from zero while the raw activity history stays intact for audit.
    sdr_assigned_at: Optional[datetime] = None
    outreach_lane: Optional[str] = Field(default=None, index=True)
    sequence_status: Optional[str] = Field(default=None, index=True)
    # Manual per-prospect sourcing status (see CONTACT_STATUS_VALUES). Distinct
    # from sequence_status, which call/LinkedIn automation drives. Set by reps on
    # the prospect detail page.
    account_status: Optional[str] = Field(default=None, index=True)
    # Why the prospect was last moved to Not the Right Prospect / Reach Out Later / DND.
    account_status_reason: Optional[str] = Field(default=None, sa_column=Column(Text))
    # Marketing Inbound origin (see Company.lead_origin).
    lead_origin: Optional[str] = Field(default=None, index=True)
    marketing_channel: Optional[str] = None
    # First-touch campaign / asset / UTM fields of the lead (migration 521); never overwritten.
    marketing_attribution: Optional[dict] = Field(default=None, sa_column=Column(JSONB, nullable=True))
    marketing_added_at: Optional[datetime] = None
    marketing_moved_at: Optional[datetime] = None
    instantly_status: Optional[str] = None
    instantly_campaign_id: Optional[str] = None
    warm_intro_strength: Optional[int] = None
    warm_intro_path: Optional[Any] = Field(default=None, sa_column=Column(JSONB))
    conversation_starter: Optional[str] = None
    personalization_notes: Optional[str] = None
    talking_points: Optional[Any] = Field(default=None, sa_column=Column(JSONB))
    # Per-channel tracking
    email_open_count: int = Field(default=0)
    email_click_count: int = Field(default=0)
    # Instantly reports LIFETIME open/click totals per lead, so a reassignment
    # reset would be undone on the next poll ("7 > 0, restore 7"). These hold
    # the totals wiped at reassignment; the poller reports `lead_total - baseline`
    # so the new SDR only sees engagement earned since they took over.
    instantly_open_baseline: int = Field(default=0)
    instantly_click_baseline: int = Field(default=0)
    email_last_opened_at: Optional[datetime] = None
    call_status: Optional[str] = None   # none | attempted | connected | voicemail | callback
    call_disposition: Optional[str] = None  # interested | not_interested | callback | wrong_number | no_answer
    call_notes: Optional[str] = None
    call_last_at: Optional[datetime] = None
    linkedin_status: Optional[str] = None  # none | sent | inmail | accepted | follow_up | meeting_booked | meeting_rejected
    linkedin_last_at: Optional[datetime] = None
    timezone: Optional[str] = None
    # Spec 53.6: verified, inferred or fallback (gtm/modules/prospects/zone_trust.py).
    timezone_source: Optional[str] = None
    # Rep-selected follow-up timestamp for "interested_follow_up_required" /
    # "call_back_later_rescheduled" dispositions. Auto-cleared by
    # apply_call_disposition_effects when disposition leaves that bucket.
    next_followup_at: Optional[datetime] = Field(default=None, index=True)
    # Event tags (e.g. "CS Summit, London") — a prospect can be tagged to
    # several. Normalized via app.services.event_tags; filterable in Prospecting.
    events: list[str] = Field(
        default_factory=list,
        sa_column=Column(ARRAY(String), nullable=False, server_default="{}"),
    )
    created_at: datetime = Field(default_factory=datetime.utcnow, index=True)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class ContactCreate(ContactBase):
    company_id: Optional[UUID] = None
    # Optional explicit owners (honoured for admins only). On a Marketing Inbound
    # add they pick the marketing AE/SDR for this prospect.
    assigned_to_id: Optional[UUID] = None
    sdr_id: Optional[UUID] = None
    # Marketing Inbound only: the channel this lead came from.
    marketing_channel: Optional[str] = None
    # Marketing Inbound only: the lead's campaign / asset / UTM fields, kept as first touch.
    marketing_attribution: Optional[dict] = None
    # Marketing Inbound only: free-text context about the person. Saved as the
    # prospect's first note (detail page) and comment (Comments column).
    additional_notes: Optional[str] = None
    additional_phones: Optional[Any] = None
    persona_type: Optional[str] = None

    @field_validator("linkedin_url")
    @classmethod
    def _web_link_only(cls, value: Optional[str]) -> Optional[str]:
        # The UI renders this as a clickable link: a javascript: value ran in
        # the CRM origin for every viewer who clicked it. 422 on non-web schemes.
        return clean_web_url(value)


class ContactBoardCard(SQLModel):
    """Slim projection for the prospect kanban board.

    The board renders thousands of cards and needs about twenty fields, but
    ``ContactRead`` carries the whole enrichment record. Measured over
    production-shaped rows that is **6,414 bytes per contact**, of which
    ``enrichment_data`` alone is 4,197 — so the board's old
    "fetch the first 500" cost 3 MB to show 8% of the prospects, and fetching
    all 5,935 would have cost 36 MB.

    This projection is ~450 bytes per contact, which makes loading the FULL
    board cheaper than loading a truncated one used to be. Keep it that way:
    only add a field here if a card or a board filter actually reads it.
    """

    id: UUID
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    email: Optional[str] = None
    title: Optional[str] = None
    phone: Optional[str] = None
    linkedin_url: Optional[str] = None
    persona: Optional[str] = None

    company_id: Optional[UUID] = None
    company_name: Optional[str] = None

    assigned_to_id: Optional[UUID] = None
    assigned_to_name: Optional[str] = None
    sdr_id: Optional[UUID] = None
    sdr_name: Optional[str] = None

    # Drive the column the card lands in — see `prospectStage` on the client.
    outreach_lane: Optional[str] = None
    sequence_status: Optional[str] = None
    instantly_status: Optional[str] = None
    tracking_stage: Optional[str] = None
    tracking_summary: Optional[str] = None
    tracking_score: Optional[float] = None
    tracking_label: Optional[str] = None
    # Not rendered on the card, but the board's per-column CSV export writes a
    # "Last Activity" column from it — dropping it here would silently empty
    # that column.
    tracking_last_activity_at: Optional[datetime] = None

    @classmethod
    def from_read(cls, contact: "ContactRead") -> "ContactBoardCard":
        return cls.model_validate(contact, from_attributes=True)

    @field_validator("linkedin_url", mode="before")
    @classmethod
    def _hide_unsafe_link(cls, value: Any) -> Optional[str]:
        return safe_web_url_or_none(value)


class ContactRead(ContactBase):
    id: UUID
    company_id: Optional[UUID] = None
    company_name: Optional[str] = None  # populated via SQL JOIN in ContactRepository
    # Account context for the prospects table, populated by
    # list_with_company_name (never client-written): the ACCOUNT's status (so a
    # reach_out_later/parked account is labeled on its prospects) and the
    # domain-mismatch flag (email domain doesn't belong to the account's domain
    # family — a "check this mapping" badge, not a filter).
    company_account_status: Optional[str] = None
    account_domain_mismatch: Optional[bool] = None
    events: list[str] = []
    enriched_at: Optional[datetime] = None
    enrichment_data: Optional[Any] = None
    additional_phones: Optional[Any] = None
    persona_type: Optional[str] = None
    assigned_to_id: Optional[UUID] = None    # AE
    assigned_to_name: Optional[str] = None   # populated via JOIN
    assigned_rep_email: Optional[str] = None
    sdr_id: Optional[UUID] = None            # SDR
    sdr_name: Optional[str] = None           # populated via JOIN
    sdr_assigned_at: Optional[datetime] = None
    outreach_lane: Optional[str] = None
    sequence_status: Optional[str] = None
    account_status: Optional[str] = None
    account_status_reason: Optional[str] = None
    lead_origin: Optional[str] = None
    marketing_channel: Optional[str] = None
    marketing_attribution: Optional[dict] = None
    instantly_status: Optional[str] = None
    instantly_campaign_id: Optional[str] = None
    warm_intro_strength: Optional[int] = None
    warm_intro_path: Optional[Any] = None
    conversation_starter: Optional[str] = None
    personalization_notes: Optional[str] = None
    talking_points: Optional[Any] = None
    tracking_stage: Optional[str] = None
    tracking_summary: Optional[str] = None
    tracking_score: Optional[int] = None
    tracking_label: Optional[str] = None
    tracking_last_activity_at: Optional[datetime] = None
    # Per-channel tracking
    email_open_count: int = 0
    email_click_count: int = 0
    email_last_opened_at: Optional[datetime] = None
    call_status: Optional[str] = None
    call_disposition: Optional[str] = None
    call_notes: Optional[str] = None
    call_last_at: Optional[datetime] = None
    linkedin_status: Optional[str] = None
    linkedin_last_at: Optional[datetime] = None
    timezone: Optional[str] = None
    next_followup_at: Optional[datetime] = None
    # Computed aggregate: count of activities of type='call' for this contact.
    # Populated by ContactRepository.list_with_company_name; never written by clients.
    call_attempt_count: int = 0
    # Computed: the most recent rep comment (activity type='comment') + how many
    # exist. Populated by list_with_company_name; comments themselves live as
    # Activity rows so the full history is in the timeline / GET /activities.
    latest_comment: Optional[str] = None
    comment_count: int = 0
    # Last-touch-by-channel: who did it and when, derived from the most recent
    # Activity row per type (call/email/linkedin), joined to its creator.
    # Populated by list_with_company_name; not written by clients.
    last_call_by: Optional[str] = None
    last_call_touch_at: Optional[datetime] = None
    last_email_by: Optional[str] = None
    last_email_touch_at: Optional[datetime] = None
    last_linkedin_by: Optional[str] = None
    last_linkedin_touch_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime

    @field_validator("linkedin_url", mode="before")
    @classmethod
    def _hide_unsafe_link(cls, value: Any) -> Optional[str]:
        # Rows saved before writes were validated may still hold a
        # javascript:/data: link; never hand one to a client.
        return safe_web_url_or_none(value)


class ContactUpdate(SQLModel):
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    email: Optional[str] = None
    email_verified: Optional[bool] = None
    phone: Optional[str] = None
    title: Optional[str] = None
    seniority: Optional[str] = None
    linkedin_url: Optional[str] = None
    persona: Optional[str] = None
    company_id: Optional[UUID] = None
    enriched_at: Optional[datetime] = None
    enrichment_data: Optional[Any] = None
    additional_phones: Optional[Any] = None
    persona_type: Optional[str] = None
    assigned_to_id: Optional[UUID] = None
    assigned_rep_email: Optional[str] = None
    sdr_id: Optional[UUID] = None
    sdr_name: Optional[str] = None
    outreach_lane: Optional[str] = None
    sequence_status: Optional[str] = None
    account_status: Optional[str] = None
    account_status_reason: Optional[str] = None
    instantly_status: Optional[str] = None
    instantly_campaign_id: Optional[str] = None
    warm_intro_strength: Optional[int] = None
    warm_intro_path: Optional[Any] = None
    conversation_starter: Optional[str] = None
    personalization_notes: Optional[str] = None
    talking_points: Optional[Any] = None
    email_open_count: Optional[int] = None
    email_click_count: Optional[int] = None
    email_last_opened_at: Optional[datetime] = None
    call_status: Optional[str] = None
    call_disposition: Optional[str] = None
    call_notes: Optional[str] = None
    call_last_at: Optional[datetime] = None
    linkedin_status: Optional[str] = None
    linkedin_last_at: Optional[datetime] = None
    timezone: Optional[str] = None
    next_followup_at: Optional[datetime] = None
    # Not a Contact column — popped off before the update loop. Set when this
    # save came from an Outreach Sequence cadence task (Call/LinkedIn/Email
    # dialogs reused as-is); on success it advances that task's Enrollment to
    # its next step. See app.services.sequences.complete_cadence_step.
    cadence_task_id: Optional[UUID] = None

    # Both name columns are NOT NULL: a blank or null name would otherwise pass
    # here and fail at the database as a 500. Only runs when a name is sent.
    @field_validator("first_name", mode="before")
    @classmethod
    def _require_first_name(cls, value: Any) -> str:
        name = str(value or "").strip()
        if not name:
            raise ValueError("first_name cannot be empty")
        return name

    @field_validator("last_name", mode="before")
    @classmethod
    def _trim_last_name(cls, value: Any) -> str:
        return str(value or "").strip()

    @field_validator("linkedin_url")
    @classmethod
    def _web_link_only(cls, value: Optional[str]) -> Optional[str]:
        return clean_web_url(value)

    @field_validator("account_status", mode="before")
    @classmethod
    def _validate_account_status(cls, value):
        """Accept a canonical status, blank (→ clear), or reject anything else."""
        if value is None:
            return None
        normalized = str(value).strip().lower()
        if not normalized:
            return None
        if normalized not in CONTACT_STATUS_VALUES:
            raise ValueError(
                f"account_status must be one of {sorted(CONTACT_STATUS_VALUES)} or empty"
            )
        return normalized


# Numbers go in E.164 as they're saved, from either app (gtm.modules.prospects.phones).
from gtm.modules.prospects import phones as _phones  # noqa: E402

_phones.listen(Contact)
