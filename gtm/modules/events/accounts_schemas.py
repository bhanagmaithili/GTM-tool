"""What the event page's account list, import, sequences and booth schedule exchange."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime

Group = Literal["new_to_beacon", "already_prospected", "active_deal", "existing_customer", "not_attending_but_should"]
MatchKind = Literal["domain", "name", "manual", "near", "none"]


class ImportRow(BaseModel):
    company: str = Field(default="", max_length=300)
    domain: str = Field(default="", max_length=300)
    role: str | None = Field(default=None, max_length=20)


class ImportIn(BaseModel):
    """A list as rows, or as the text of a CSV or TSV file with a header row. Both are read the same way."""

    rows: list[ImportRow] = Field(default_factory=list, max_length=2000)
    csv: str | None = Field(default=None, max_length=2_000_000)
    filename: str | None = Field(default=None, max_length=300)
    not_attending: bool = Field(
        default=False,
        description="The list is companies that should be at the event but aren't (for example past attendees): they go in the Not attending but should group.",
    )
    # Row number (as the preview numbered it) to the account a person chose, or null to keep the row as it came. Only a person's choice links a near match.
    do_not_contact: list[str] = Field(
        default_factory=list,
        max_length=50000,
        description="Domains (or emails) that must not be on the list. Applied first: a row whose domain, or whose matched account's domain, is here is left out and reported.",
    )
    do_not_contact_text: str | None = Field(
        default=None,
        max_length=2_000_000,
        description="The same as a file's text: one domain or email per line, or separated by commas, semicolons or tabs.",
    )
    links: dict[int, uuid.UUID | None] = Field(default_factory=dict)


class ImportLine(BaseModel):
    row: int
    company: str
    domain: str
    outcome: Literal["match", "suggest", "none", "already_on_event", "repeat_in_file", "empty", "do_not_contact"]
    match_kind: MatchKind
    account_id: uuid.UUID | None = None
    account_name: str | None = None
    suggested_id: uuid.UUID | None = None
    suggested_name: str | None = None
    group: Group | None = None
    note: str | None = None
    ae: PersonRef | None = None
    sdr: PersonRef | None = None


class ImportSplitCount(BaseModel):
    key: str
    label: str
    count: int


class ImportSplit(BaseModel):
    """What is in the list, before anything is sent to review. Counted over the rows that would be added."""

    considered: int = Field(description="Rows that would be added: the number every count below is out of.")
    matched: int = Field(description="Added rows tied to an account in the CRM.")
    not_in_crm: int = Field(description="Added rows with no account in the CRM yet (loose-name suggestions included).")
    groups: list[ImportSplitCount] = Field(
        description="Exclusive: every added row is in exactly one, so they add up to considered."
    )
    flags: list[ImportSplitCount] = Field(description="Not exclusive: a row can be in several, or none.")


class ImportPreview(BaseModel):
    rows: int
    matched: int
    suggested: int = Field(description="Near matches left for a person to decide.")
    unmatched: int
    already_on_event: int
    repeats: int
    empty: int
    excluded_do_not_contact: int = Field(
        0, description="Rows left out because their domain is on the do-not-contact list."
    )
    do_not_contact_emails_not_applied: int = Field(
        0,
        description="Emails on the list. They name people, not companies, so they leave no company out; people stay protected by each person's own do-not-contact.",
    )
    will_add: int
    unowned: int = Field(description="Rows that would be added with no AE and no SDR.")
    by_group: dict[str, int]
    lines: list[ImportLine]
    accounts_created: int = Field(0, description="Always 0: an import never creates an account.")
    will_go_to_review: int = Field(
        0,
        description="How many of the rows that would be added wait for an approver; an import adds nothing to the list directly.",
    )
    split: ImportSplit | None = Field(
        None, description="What is in the list (groups and flags), counted with the same rules as the review queue."
    )


class ImportDone(BaseModel):
    import_id: uuid.UUID
    added: int
    already_there: int
    unmatched: int
    accounts_created: int = 0
    sent_to_review: int = Field(
        0, description="How many of the added accounts wait for an approver before they join the event's list."
    )


class ResearchView(BaseModel):
    """Why a company found by the fit research is on the event's list."""

    evidence: Literal["named_person", "designation", "company_only"] | None = None
    titles: list[str] = []
    source_url: str | None = None
    icp_verdict: str | None = None
    persona_match: str | None = None
    role: str | None = None
    edition: int | None = None


class EventAccount(BaseModel):
    id: uuid.UUID
    account_id: uuid.UUID | None = None
    name: str
    abm_tier: str | None = Field(
        default=None,
        description="The account's ABM tier (tier_1, tier_2, tier_3); None when not on the hunt list or not matched yet.",
    )
    segment: str | None = Field(
        default=None,
        description="The account's segment: its Sales motion (M1, M2, M4); None when not set or not matched yet.",
    )
    domain: str | None = None
    matched: bool
    match_kind: MatchKind
    suggested_id: uuid.UUID | None = None
    suggested_name: str | None = None
    group: Group
    crm_group: Group
    attending: bool
    role: str | None = None
    source: str
    research: ResearchView | None = Field(
        default=None, description="Why a company found by the fit research is on the list; None for every other row."
    )
    ae: PersonRef | None = None
    sdr: PersonRef | None = None
    owner_set_here: bool = Field(
        description="True when the owner was chosen for this event, rather than read from the account."
    )
    unowned: bool
    mine: bool = Field(
        default=False, description="True when the signed-in user is this company's AE or SDR for the event."
    )
    status: str | None = None
    deal_id: uuid.UUID | None = None
    deal_stage: str | None = None
    deal_owner: PersonRef | None = None
    rank_score: int | None = None
    rank_reason: str | None = None
    offer_ticket: bool = False
    review_state: Literal["pending", "approved", "ignored"] = "approved"
    review_comment: str | None = None
    reviewed_by: PersonRef | None = None
    reviewed_at: UtcDatetime | None = None


class AccountList(BaseModel):
    event_id: uuid.UUID
    can_edit: bool
    total: int
    unowned: int
    by_group: dict[str, int]
    items: list[EventAccount]
    pending_review: int = Field(0, description="Rows waiting for an approver. They are not in the list or its counts.")
    ignored: int = Field(
        0, description="Rows an approver ignored, with a reason. They are not in the list or its counts."
    )


class OwnerChange(BaseModel):
    ae_id: uuid.UUID | None = None
    sdr_id: uuid.UUID | None = None
    set_ae: bool = False
    set_sdr: bool = False


class LinkIn(BaseModel):
    account_id: uuid.UUID


class AccountsSettings(BaseModel):
    unowned_alert_weeks: int = Field(ge=1, le=26)
    unconfirmed_meetings_days: int = Field(ge=1, le=14)
    task_escalation: dict[str, list[str]] = Field(
        default_factory=dict,
        description="Who an event task goes up to after its owner, by role: a marketing-owned task and a sales-owned one each have a list.",
    )
    pass_approvers: dict[str, list[uuid.UUID]] = Field(
        default_factory=dict,
        description="The approver chain for event passes: head_of_sales, then final. Empty: the roles Beacon's defaults name.",
    )


class SequenceStartIn(BaseModel):
    sequence_id: uuid.UUID
    group: Group
    account_ids: list[uuid.UUID] = Field(
        default_factory=list,
        max_length=2000,
        description="Narrow the group to these event accounts. Empty: the whole group.",
    )


class SequenceLeftOut(BaseModel):
    name: str
    reason: str


class SequenceInvite(BaseModel):
    """An account with an active deal: no enrolment, a personal-invite task for the deal owner instead."""

    account_id: uuid.UUID
    account_name: str
    owner: PersonRef
    task_made: bool = Field(
        True, description="False when this account already had its invite task for the event (nothing new is made)."
    )


class SequenceStarted(BaseModel):
    group: Group
    sequence_id: uuid.UUID
    accounts: int
    people: int
    enrolled: int
    queued: int
    left_out: list[SequenceLeftOut]
    invites: list[SequenceInvite] = Field(
        default_factory=list,
        description="Active-deal accounts that got a personal-invite task for the deal owner instead of enrolment.",
    )


class SequencePreviewPerson(BaseModel):
    prospect_id: uuid.UUID
    name: str
    title: str | None = None
    account_id: uuid.UUID | None = None
    account_name: str | None = None
    status: Literal["will_start", "left_out"]
    reason: str | None = Field(None, description="Why they are left out: the enrol check's own words.")
    flags: list[Literal["customer", "ceo", "below_director", "open_deal"]] = Field(
        default_factory=list, description="Labels only: these people still start, so look at them first."
    )


class SequencePreviewCounts(BaseModel):
    people: int
    will_start: int
    left_out: int
    accounts: int
    invites: int = Field(
        0, description="Active-deal accounts that would get a personal-invite task instead of enrolment."
    )


class SequencePreview(BaseModel):
    """Who a start would pick, read-only: the same selection and the same checks as a real start. Nothing is written."""

    group: Group
    sequence_id: uuid.UUID
    counts: SequencePreviewCounts
    people: list[SequencePreviewPerson]
    invites: list[SequenceInvite] = Field(
        default_factory=list,
        description="Personal-invite tasks that a start would make (task_made false: already made).",
    )


class EventSequence(BaseModel):
    id: uuid.UUID
    group: Group
    sequence_id: uuid.UUID
    sequence_name: str
    people_enrolled: int
    people_left_out: int
    started_at: UtcDatetime
    started_by: PersonRef | None = None


class BoothSlotIn(BaseModel):
    starts_at: datetime
    ends_at: datetime
    host_user_id: uuid.UUID | None = None
    note: str | None = Field(default=None, max_length=500)


class BoothSlotChange(BaseModel):
    host_user_id: uuid.UUID | None = None
    set_host: bool = False
    note: str | None = None


class BoothSlotBook(BaseModel):
    account_id: uuid.UUID | None = None
    title: str | None = Field(default=None, max_length=200)
    meeting_id: uuid.UUID | None = Field(
        default=None, description="An existing meeting to put on this slot, instead of a new one."
    )


class BoothSlot(BaseModel):
    id: uuid.UUID
    event_id: uuid.UUID
    starts_at: UtcDatetime
    ends_at: UtcDatetime
    host: PersonRef | None = None
    meeting_id: uuid.UUID | None = None
    meeting_title: str | None = None
    account_id: uuid.UUID | None = None
    account_name: str | None = None
    confirmed: bool
    open: bool
    note: str | None = None


class BoothSchedule(BaseModel):
    event_id: uuid.UUID
    can_edit: bool
    unconfirmed_days: int
    unconfirmed: int
    open_slots: int
    meetings: int = Field(
        0, description="Meetings tagged to this event (the booth's own, by event), however they were booked. Read only."
    )
    items: list[BoothSlot]


class FitSummary(BaseModel):
    event_id: uuid.UUID
    scored: bool
    scored_at: UtcDatetime | None = None
    summary: dict = Field(default_factory=dict)
    accounts: list[dict] = Field(default_factory=list)
    recommendation: str | None = None
    slot_ready: bool = False
    running: bool = Field(
        default=False, description="A scoring run is in line or going. Big events are scored 50 participants at a time."
    )
    parts_done: int = Field(default=0, description="While running: how many parts of the scoring are finished.")
    parts_total: int = Field(default=0, description="While running: how many parts the scoring has.")
    run_status: str | None = Field(default=None, description="The last scoring run's status.")
    run_error: str | None = None


class SlotRunStarted(BaseModel):
    run_id: uuid.UUID
