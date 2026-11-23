from __future__ import annotations

import uuid
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from gtm.modules.prospect_runs.email_schemas import EmailCheck
from gtm.platform.picklists import PicklistOption
from gtm.platform.schemas import FieldSource, HistoryEntry, PersonRef
from gtm.platform.types import UtcDatetime

ProspectSort = Literal["recent", "name_asc", "name_desc", "company_asc", "company_desc", "touched", "touched_asc", "followup", "assigned_desc"]


class AccountRef(BaseModel):
    id: uuid.UUID
    name: str
    domain: str
    lead_origin: str | None = Field(None, description="marketing for a marketing-only account.")
    marketing_channel: str | None = Field(None, description="The marketing channel the account came from, as stored.")
    events: list[str] = Field(default_factory=list, description="The events the account came from.")
    status: str | None = Field(description="The account's status; parked accounts take their prospects out of the queue.")


class ProspectCampaign(BaseModel):
    """The sequence someone is in now, and how it's gone with them in it."""

    sequence_id: uuid.UUID
    sequence_name: str
    step: int
    of: int
    reviewed: bool = Field(description="Its drafts wait on Review & send, rather than sending by themselves.")
    latest_state: Literal["planned", "sent", "positive", "negative", "meeting"] | None = Field(default=None, description="Their latest answer since this campaign began, else sent if anything has gone, else planned.")


class ProspectListItem(BaseModel):
    id: uuid.UUID
    name: str
    title: str | None
    email: str | None
    email_verified: bool
    phone: str | None
    linkedin_url: str | None
    persona: str | None
    seniority: str | None
    timezone: str | None
    timezone_source: Literal["verified", "inferred", "fallback"] | None = Field(None, description="How far their time zone can be trusted (spec 53.6). fallback is only a default guess: show Time zone unknown, never in or after hours, and never block a call.")
    status: str | None = Field(description="Where they stand: a person's decision, else worked out from deals, meetings and touches.")
    sequence_status: str | None
    call_disposition: str | None
    linkedin_status: str | None
    account: AccountRef | None
    owner: PersonRef | None
    sdr: PersonRef | None
    calls: int = Field(description="Calls since the current SDR took the prospect.")
    email_opens: int
    events: list[str]
    lead_origin: str | None
    marketing_channel: str | None = Field(description="The marketing channel they came from, as stored: a key, or key:option.")
    marketing_attribution: dict[str, str] | None = Field(None, description="Campaign, asset and UTM fields of the lead they came from.")
    domain_mismatch: bool = Field(description="The email's domain isn't one of the account's: check the mapping.")
    campaign: ProspectCampaign | None = None
    last_touch_at: UtcDatetime | None
    next_followup_at: UtcDatetime | None
    created_at: UtcDatetime
    assigned_at: UtcDatetime | None = Field(default=None, description="When the current AE or SDR was assigned; None when that was before it was recorded, or nobody owns them. In Partnerships, the date the company's partner AE or SDR was assigned.")
    buying_role: str | None = Field(description="The part they play, from the Prospecting Agent or the migration's title rule: economic_buyer, champion, second_budget, signer or adjacent.")
    prospect_status: str | None = Field(description="ready, pending_review, rejected or suppressed. Only ready people get campaign drafts.")
    email_grade: str | None = Field(description="A to F as graded. No grade on an existing email counts as B; a found email with no grade is stored as C.")
    email_status: str = Field(description="valid, unknown, bounced, or elsewhere (prospecting found their address at another company).")
    email_sendable: bool = Field(description="A campaign may email this address: graded A or B, not bounced or at another company, and not do not contact.")
    do_not_contact: bool
    phone_type: str | None = Field(description="mobile, direct or hq, when prospecting found the number.")
    phone_status: str = Field(description="valid, invalid or unknown.")
    cooldown_until: date | None = Field(description="Emailed recently: no new campaign before this date.")


class ProspectSummary(BaseModel):
    """Counts over every prospect matching the filters, not just one page."""

    total: int
    followups_today: int
    overdue: int
    never_called: int
    called_3_plus: int
    meetings_booked: int
    emails_opened: int
    missing_email: int
    in_campaign: int
    waiting_review: int
    timezone_unknown: int = Field(0, description="No time zone, or only a default guess (spec 53.6).")


class ProspectOptions(BaseModel):
    statuses: list[PicklistOption]
    personas: list[PicklistOption]
    sequence_statuses: list[PicklistOption]
    call_outcomes: list[PicklistOption]
    linkedin_statuses: list[PicklistOption]
    account_statuses: list[PicklistOption]
    events: list[str]


class PhoneNumber(BaseModel):
    number: str
    label: str | None = None


class ProspectNote(BaseModel):
    body: str
    author: str | None
    at: UtcDatetime | None


class FieldConflict(BaseModel):
    """A value someone else found for a field a person already set. The person's stays; this sits beside it to check."""

    field: str
    value: str
    source: str = Field(description="Who found it: Studio, or the rep's sheet it came from.")


class ChannelReach(BaseModel):
    live: bool
    reason: str | None = Field(None, description="Why not, in plain words.")


class ProspectReach(BaseModel):
    """What a person's own buttons may do for this prospect, by channel."""

    email: ChannelReach
    call: ChannelReach
    linkedin: ChannelReach
    note: str | None = Field(None, description="Something to know before writing, that doesn't stop them.")


class ZoneCount(BaseModel):
    region: str
    label: str
    count: int


class TheirTime(BaseModel):
    email: str
    prospect_id: uuid.UUID
    name: str | None
    timezone: str | None = Field(description="Their own, else where they are, their phone or their company's HQ. None when nothing says.")


class ProspectDetail(ProspectListItem):
    never_enrolled: str | None = Field(None, description="Why nobody can add them to a sequence, past any override: a finance title, or a deleted or merged account.")
    their_timezone: str | None = Field(None, description="The zone their time is shown in: their own, else where they are, their phone or their company's HQ (spec 41.3).")
    first_name: str
    last_name: str
    additional_phones: list[PhoneNumber]
    status_reason: str | None
    instantly_status: str | None
    outreach_lane: str | None
    enriched_at: UtcDatetime | None
    updated_at: UtcDatetime
    provenance: dict[str, FieldSource]
    conversation_starter: str | None
    personalization_notes: str | None
    talking_points: list[str]
    notes: list[ProspectNote] = Field(description="Notes kept on the classic prospect page, newest first.")
    version: int
    persona_match: str | None = Field(description="core or adjacent. Adjacent people wait for a person's review.")
    why_this_person: str | None
    evidence_url: str | None
    rank: int | None = Field(description="Where the Prospecting Agent ranked them at the account; 1 is the best fit.")
    role_verified_at: UtcDatetime | None
    prospected_at: UtcDatetime | None
    do_not_contact_reason: str | None
    email_source: str | None
    phone_source: str | None
    location: str | None
    left_company_suspected: bool
    email_other_company: str | None = Field(description="The address prospecting found at another company; it's never used to send.")
    history_outcome: str | None = Field(description="What their campaign history came to: no_reply, replied_positive, replied_negative, opted_out, bounced, out_of_office or none.")
    touch_count: int | None
    last_channel: str | None
    last_touched_at: UtcDatetime | None
    past_companies: list[str]
    source_detail: str | None = Field(description="Where the record came from, such as whose sheet it was on.")
    email_check: EmailCheck | None = Field(None, description="Whether their address looks wrong, and what checking it found.")
    conflicts: list[FieldConflict]


class ProspectPatch(BaseModel):
    """Fields edited in place on the prospect page. Status and owners have their own actions."""

    model_config = ConfigDict(extra="forbid")

    version: int = Field(description="The version the edit was based on; a mismatch answers 409.")
    first_name: str | None = Field(default=None, max_length=100)
    last_name: str | None = Field(default=None, max_length=100)
    title: str | None = Field(default=None, max_length=200)
    seniority: str | None = Field(default=None, max_length=50)
    email: str | None = Field(default=None, max_length=254)
    phone: str | None = Field(default=None, max_length=40)
    additional_phones: list[PhoneNumber] | None = Field(default=None, max_length=10)
    linkedin_url: str | None = Field(default=None, max_length=300)
    timezone: str | None = Field(default=None, max_length=64)


VIA_DESCRIPTION = (
    'How a classic write was made, when the activity log recorded it: "app", "upload", "bulk", "assignment", '
    '"marketing", "system" (a background job), or "backfill" (written when the activity log started).'
)


class ProspectHistoryEntry(HistoryEntry):
    """One entry in a prospect's history, merged from both change logs; a change both recorded appears once."""

    kind: Literal["created", "changed", "deleted", "status", "note"]
    actor_name: str | None = Field(default=None, description="Who, when the log kept a name but no teammate to link, such as a backfilled add's uploader.")
    via: str | None = Field(default=None, description=VIA_DESCRIPTION)
    note: str | None = Field(default=None, description="A note's text; for a backfilled add, how its uploader was worked out.")


class DeletedProspect(BaseModel):
    """A prospect deleted for good: who deleted it and when. Its history stays readable by id."""

    id: uuid.UUID
    name: str | None
    account_name: str | None
    actor: PersonRef | None
    actor_name: str | None = Field(description="Who deleted it, when there's no teammate to link.")
    via: str | None = Field(description=VIA_DESCRIPTION)
    deleted_at: UtcDatetime


class IntelResearch(BaseModel):
    """The Sourcing Qualifier's latest research on the account."""

    verdict: str | None
    tier: str | None
    icp_fit: int | None
    intent: int | None
    motion: str | None
    lead_package: str | None
    reason: str | None
    icp_why: str | None
    intent_why: str | None
    signals: list[str]
    researched_at: UtcDatetime | None


class IntelIntent(BaseModel):
    """The Intent agent's latest check of the account."""

    score: int | None
    trend: str | None
    segment: str
    checked_at: UtcDatetime | None
    alert: str | None = Field(description="The open high-intent alert's title, if there is one.")


class IntelSignal(BaseModel):
    source: str
    type: str | None
    polarity: str
    is_trigger: bool
    detail: str | None
    person: str | None
    about_them: bool = Field(description="About this prospect, not just their company.")
    date: str | None
    url: str | None
    seen_at: UtcDatetime


class IntelEvent(BaseModel):
    name: str
    date: str | None
    role: str | None
    edition_year: int | None
    url: str | None


class IntelDeal(BaseModel):
    id: uuid.UUID
    name: str
    stage: str
    on_deal: bool = Field(description="This prospect is linked to the deal.")


class ProspectIntel(BaseModel):
    """What the agents and captured signals say about a prospect and their account."""

    research: IntelResearch | None
    intent: IntelIntent | None
    signals: list[IntelSignal]
    events: list[IntelEvent]
    deals: list[IntelDeal]
