from datetime import date, datetime
from typing import Any, Optional
from uuid import UUID, uuid4

from pydantic import field_validator
from sqlalchemy import Column, Numeric, String, Text, event
from sqlalchemy.orm.attributes import set_committed_value
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel

from app.models.meeting import to_naive_utc
from app.models.money import MoneyDecimal


# ── Stage definitions ────────────────────────────────────────────────────────

DEAL_STAGES = [
    "reprospect", "discovery_scheduled", "discovery_done", "demo_scheduled", "demo_done", "qualified_lead",
    "poc_agreed", "poc_wip", "poc_done", "commercial_negotiation", "msa_review", "workshop",
    "closed_won", "backlog", "churned", "closed_lost", "not_a_fit", "cold", "on_hold", "nurture", "closed",
]

PROSPECT_STAGES = [
    "cold_account", "prospecting", "in_progress", "converted", "blocked", "not_a_fit",
]

ALL_STAGES = frozenset(DEAL_STAGES + PROSPECT_STAGES)

PRIORITIES = frozenset(["urgent", "high", "normal", "low"])

# ── MEDDPICC qualification framework ────────────────────────────────────────

MEDDPICC_FIELDS = [
    "metrics", "economic_buyer", "decision_criteria", "decision_process",
    "paper_process", "identify_pain", "champion", "competition",
]

MEDDPICC_MAX_LEVEL = 3


def meddpicc_level(value: Any) -> int:
    """A stored MEDDPICC level as an int 0-3, whatever shape it was saved in.

    Writers store ints, but PUT /deals used to accept any JSON, so a "2" (or
    junk) could land on one deal and every board read that compared it with an
    int raised — one bad row 500'd /deals/board for the whole team. Readers go
    through here: digit strings count, anything unreadable counts as 0.
    """
    if isinstance(value, bool):
        return 0
    if isinstance(value, int):
        level = value
    elif isinstance(value, float) and value.is_integer():
        level = int(value)
    elif isinstance(value, str) and value.strip().isdigit():
        level = int(value.strip())
    else:
        return 0
    return max(0, min(MEDDPICC_MAX_LEVEL, level))


def _validated_meddpicc_level(field: str, value: Any) -> int | None:
    """Strict write-side check: a whole number 0-3, or None to clear the field.

    Digit strings are accepted and normalised so a client echoing back a legacy
    "2" can still save the deal (and heals the row) instead of being stuck.
    """
    if value is None:
        return None
    level: int | None = None
    if isinstance(value, int) and not isinstance(value, bool):
        level = value
    elif isinstance(value, str) and value.strip().isdigit():
        level = int(value.strip())
    if level is None or not 0 <= level <= MEDDPICC_MAX_LEVEL:
        raise ValueError(
            f"qualification.meddpicc.{field} must be a whole number from 0 to {MEDDPICC_MAX_LEVEL}"
        )
    return level


def validate_qualification_payload(value: Any) -> Any:
    """Validate the MEDDPICC levels inside a qualification write.

    Only ``meddpicc`` is checked; the rest of the JSON (details, AI output,
    close reasons) is free-form. Unknown keys inside ``meddpicc`` pass through
    untouched so a stale legacy key can never block a save.
    """
    if value is None:
        return None
    if not isinstance(value, dict):
        raise ValueError("qualification must be an object")
    meddpicc = value.get("meddpicc")
    if meddpicc is None:
        return value
    if not isinstance(meddpicc, dict):
        raise ValueError("qualification.meddpicc must be an object of levels")
    cleaned = {
        key: _validated_meddpicc_level(key, level) if key in MEDDPICC_FIELDS else level
        for key, level in meddpicc.items()
    }
    return {**value, "meddpicc": cleaned}


def qualification_as_object(qualification: Any) -> dict:
    """A qualification as one object: an array (the MEDDPICC read's old writer on a JSON-null one) merged in order, last
    winning; anything else empty. Same rule as gtm.modules.deals.meddpicc.as_object."""
    if isinstance(qualification, dict):
        return qualification
    merged: dict = {}
    for part in qualification if isinstance(qualification, list) else []:
        if isinstance(part, dict):
            merged.update(part)
    return merged


def compute_meddpicc_score(qualification: dict | None) -> int | None:
    """Compute MEDDPICC score (0-100) from qualification.meddpicc dict.

    Each of the 8 dimensions is scored 0-3 (not_started, identified,
    validated, confirmed). A dimension's level only counts toward the score
    if it has actual captured evidence (Rep notes and evidence) behind it —
    same standard the Flag Matrix already requires before calling something
    Green. A "Confirmed" with no notes contributes 0, not 3, so the score and
    the Flag Matrix / Forecast Category can never disagree the way a
    level-only score used to (100% score while still "Best Case", not
    "Commit"). Total 0-24, scaled to 0-100.
    """
    qualification = qualification_as_object(qualification)
    if not qualification:
        return None
    meddpicc = qualification.get("meddpicc")
    if not meddpicc or not isinstance(meddpicc, dict):
        return None
    from app.services.meddpicc_updates import detail_has_capture, get_meddpicc_detail

    total = 0
    filled = 0
    for f in MEDDPICC_FIELDS:
        level = meddpicc_level(meddpicc.get(f))
        if level > 0 and detail_has_capture(get_meddpicc_detail(qualification, f)):
            total += level
            filled += 1
    if filled == 0:
        return None
    return round(total / 24 * 100)


# ── Deal ─────────────────────────────────────────────────────────────────────

class DealBase(SQLModel):
    name: str
    pipeline_type: str = "deal"
    stage: str = "reprospect"
    priority: str = "normal"
    department: Optional[str] = None
    geography: Optional[str] = None
    source: Optional[str] = None
    close_date_est: Optional[date] = None
    # Genuinely separate from close_date_est (which is the meeting date shown
    # everywhere as "Date of Meeting" / feeding Sales Analytics). This one is
    # never auto-populated — reps set it manually, after the deal exists.
    close_date: Optional[date] = None
    health: str = "green"
    health_score: Optional[int] = None
    days_in_stage: int = 0
    stage_entered_at: Optional[datetime] = None
    last_activity_at: Optional[datetime] = None
    stakeholder_count: int = 0
    owner_id: Optional[str] = None
    # Marketing lead attribution: flag + source channel dropdown (Google Ads,
    # Meta Ads, ..., Other/Events with free-text). Kept separate from `source`
    # (inbound/outbound/etc.) so the two taxonomies don't mix.
    is_marketing_lead: bool = False
    marketing_source: Optional[str] = None


class Deal(DealBase, table=True):
    # First-touch campaign / asset / UTM fields, copied from the account at creation (migration 521).
    marketing_attribution: Optional[dict] = Field(default=None, sa_column=Column(JSONB, nullable=True))

    __tablename__ = "deals"

    id: Optional[UUID] = Field(default_factory=uuid4, primary_key=True)
    company_id: Optional[UUID] = Field(default=None, foreign_key="companies.id", index=True)
    # Sales or Partnerships (spec 46.4). Left empty, a new deal takes the workspace it's made in (gtm.platform.workspace).
    workspace: Optional[str] = Field(default=None, sa_column=Column(String(16), nullable=False, server_default="sales", index=True))
    assigned_to_id: Optional[UUID] = Field(default=None, foreign_key="users.id", index=True)  # AE
    # Originating SDR, stamped from the contact at conversion so SDR-sourced
    # pipeline credit survives. Mirrors Contact.sdr_id (no hard FK, just an index).
    sdr_id: Optional[UUID] = Field(default=None, index=True)
    # Soft-delete: the deal leaves every current-state surface (board, lists,
    # pipeline value) but its activities + stage history keep counting in
    # historical outcome metrics — deleting a deal must not rewrite last
    # quarter's scorecard. Set only via the DELETE endpoint.
    # Whether the company may be researched again, and when (gtm.modules.sourcing.known).
    do_not_target: bool = Field(default=False)
    do_not_target_reason: Optional[str] = Field(default=None, sa_column=Column(Text))
    # Whether intent tracking watches it: "no" until someone changes it, "until" stops after watch_until.
    keep_watching: str = Field(default="yes")
    watch_until: Optional[date] = None
    revisit_date: Optional[date] = None
    # Set only when this is a legitimate SEPARATE deal at an account that already has one (a pilot, a second product): what is separate.
    # An unlabelled open deal is "the" deal for its account, and a second one is refused (app.services.open_deals).
    separate_label: Optional[str] = Field(default=None, sa_column=Column(String(40)))
    deleted_at: Optional[datetime] = Field(default=None, index=True)
    email_cc_alias: Optional[str] = Field(default=None, index=True)
    external_source: Optional[str] = Field(default=None, index=True)
    external_source_id: Optional[str] = Field(default=None, index=True)
    value: Optional[MoneyDecimal] = Field(default=None, sa_column=Column(Numeric(15, 2)))
    # ISO 4217 currency code for `value`. Defaults to USD so existing rows
    # stay single-currency until reps edit a deal and pick a different one.
    # See SUPPORTED_CURRENCY_CODES in frontend/src/lib/currencies.ts for the
    # canonical list (we store anything, but the picker is curated).
    currency_code: Optional[str] = Field(default="USD", sa_column=Column(String(3), nullable=True, server_default="USD"))
    qualification: Optional[Any] = Field(default=None, sa_column=Column(JSONB))
    tags: list[str] = Field(default=[], sa_column=Column(JSONB, nullable=False, server_default="[]"))
    description: Optional[str] = Field(default=None, sa_column=Column(Text))
    next_step: Optional[str] = Field(default=None, sa_column=Column(Text))
    # Timestamp for next_step itself — only moves when next_step text changes.
    # last_activity_at and updated_at are too noisy (any activity / any column
    # write bumps them), so the UI can't use them to answer "is this note
    # current?". Set in the create/update endpoints when next_step diffs.
    next_step_updated_at: Optional[datetime] = None
    # When the next step is due. Drives the pipeline reminder task, which fires a
    # one-time in-app notification to the assigned rep when this time passes.
    next_step_due_at: Optional[datetime] = None
    # Free-text qualification note ("why is this deal qualified / what's the
    # criteria"). Reps capture this once a deal reaches demo_done. Mirrors
    # next_step — a plain Text column, separate from the MEDDPICC qualification
    # JSONB above.
    qualification_reason: Optional[str] = Field(default=None, sa_column=Column(Text))
    # Per-deal priority tag (P0/P1/P2) shown as the pipeline badge. Lives on the
    # deal — not the company — because one company can have several deals at
    # different priorities.
    priority_tag: Optional[str] = Field(default=None)
    commit_to_deal: bool = Field(default=False)
    meeting_booked_with: Optional[str] = Field(default=None)
    meeting_booked_from: Optional[str] = Field(default=None)
    # Product-line categorization — multi-select, captured as a mandatory
    # field on the Qualified Lead stage-move gate (see USE_CASE_OPTIONS in
    # Pipeline.tsx). A deal can span more than one product line.
    use_case: list[str] = Field(default=[], sa_column=Column(JSONB, nullable=False, server_default="[]"))
    ai_tasks_refreshed_at: Optional[datetime] = None
    ai_tasks_input_hash: Optional[str] = None
    ai_tasks_refresh_requested_at: Optional[datetime] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class DealCreate(SQLModel):
    name: str
    pipeline_type: str = "deal"
    stage: Optional[str] = None
    priority: str = "normal"
    company_id: Optional[UUID] = None
    assigned_to_id: Optional[UUID] = None
    sdr_id: Optional[UUID] = None
    value: Optional[MoneyDecimal] = None
    currency_code: Optional[str] = None
    close_date_est: Optional[date] = None
    department: Optional[str] = None
    geography: Optional[str] = None
    source: Optional[str] = None
    description: Optional[str] = None
    next_step: Optional[str] = None
    next_step_due_at: Optional[datetime] = None
    qualification_reason: Optional[str] = None
    priority_tag: Optional[str] = None
    tags: list[str] = []
    qualification: Optional[Any] = None
    health: str = "green"
    # NOTE: owner_id is intentionally NOT accepted here. It is a dead free-text
    # column (0 rows in prod, no FK, read by nothing) — real ownership is
    # assigned_to_id. Accepting it just let API callers write junk.
    email_cc_alias: Optional[str] = None
    meeting_booked_with: Optional[str] = None
    meeting_booked_from: Optional[str] = None
    use_case: list[str] = []
    is_marketing_lead: bool = False
    marketing_source: Optional[str] = None
    marketing_attribution: Optional[dict] = None
    # Set by the frontend's "Create anyway" button after the user has already
    # seen and dismissed the duplicate-deal warning (see create_deal /
    # DuplicateDealError). False on every normal submit.
    confirm_duplicate: bool = False
    # What makes this a separate deal when the account already has an open one ("Pilot", "GetPaid"): without it, the create is refused.
    separate_label: Optional[str] = None

    @field_validator("next_step_due_at", mode="before")
    @classmethod
    def strip_timezone(cls, v: Any) -> Optional[datetime]:
        return to_naive_utc(v)

    @field_validator("qualification")
    @classmethod
    def check_qualification(cls, v: Any) -> Any:
        return validate_qualification_payload(v)


class DealRead(DealBase):
    id: UUID
    marketing_attribution: Optional[dict] = None
    company_id: Optional[UUID] = None
    assigned_to_id: Optional[UUID] = None
    sdr_id: Optional[UUID] = None
    deleted_at: Optional[datetime] = None
    email_cc_alias: Optional[str] = None
    separate_label: Optional[str] = None
    value: Optional[MoneyDecimal] = None
    currency_code: Optional[str] = None
    qualification: Optional[Any] = None
    tags: list[str] = []
    description: Optional[str] = None
    next_step: Optional[str] = None
    next_step_updated_at: Optional[datetime] = None
    next_step_due_at: Optional[datetime] = None
    qualification_reason: Optional[str] = None
    priority_tag: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    # Joined fields populated by board/detail queries
    company_name: Optional[str] = None
    assigned_rep_name: Optional[str] = None
    sdr_name: Optional[str] = None
    contact_count: int = 0
    # Stall detection — computed live by DealRepository from the workspace's
    # per-stage stuck thresholds (analytics_settings.stuck_thresholds_days,
    # BUSINESS-day dwell). stall_threshold_days is None when the current stage
    # has no configured threshold or is a closed stage; closed stages are
    # never stalled.
    stall_threshold_days: Optional[int] = None
    is_stalled: bool = False
    # Computed from qualification.meddpicc
    meddpicc_score: Optional[int] = None
    seller_engagement_at: Optional[datetime] = None
    client_engagement_at: Optional[datetime] = None
    # Signal justification — what activity drove the latest touch
    seller_engagement_signal: Optional[dict] = None  # {type, source, label}
    client_engagement_signal: Optional[dict] = None  # {type, source, label}
    seller_engagement_reason: Optional[str] = None
    client_engagement_reason: Optional[str] = None
    commit_to_deal: bool = False
    meeting_booked_with: Optional[str] = None
    meeting_booked_from: Optional[str] = None
    use_case: list[str] = []
    ai_tasks_refreshed_at: Optional[datetime] = None
    ai_tasks_refresh_requested_at: Optional[datetime] = None
    # Flag matrix — derived from qualification.meddpicc + meddpicc_details.
    # Populated alongside meddpicc_score in DealRepository.
    flags: Optional[dict[str, str]] = None  # e.g. {"metrics": "green", "champion": "yellow", ...}
    forecast_category: Optional[str] = None  # "commit" | "best_case" | "pipeline"
    flag_green_count: Optional[int] = None
    flag_yellow_count: Optional[int] = None
    flag_red_count: Optional[int] = None
    flag_blockers: Optional[list[str]] = None
    flag_yellows: Optional[list[str]] = None


class DealUpdate(SQLModel):
    name: Optional[str] = None
    pipeline_type: Optional[str] = None
    stage: Optional[str] = None
    priority: Optional[str] = None
    company_id: Optional[UUID] = None
    assigned_to_id: Optional[UUID] = None  # AE
    sdr_id: Optional[UUID] = None          # SDR
    value: Optional[MoneyDecimal] = None
    currency_code: Optional[str] = None
    close_date_est: Optional[date] = None
    close_date: Optional[date] = None
    health: Optional[str] = None
    health_score: Optional[int] = None
    qualification: Optional[Any] = None
    tags: Optional[list[str]] = None
    department: Optional[str] = None
    geography: Optional[str] = None
    source: Optional[str] = None
    description: Optional[str] = None
    next_step: Optional[str] = None
    next_step_due_at: Optional[datetime] = None
    qualification_reason: Optional[str] = None
    priority_tag: Optional[str] = None
    meeting_booked_with: Optional[str] = None
    meeting_booked_from: Optional[str] = None
    use_case: Optional[list[str]] = None
    is_marketing_lead: Optional[bool] = None
    marketing_source: Optional[str] = None
    days_in_stage: Optional[int] = None
    stage_entered_at: Optional[datetime] = None
    last_activity_at: Optional[datetime] = None
    stakeholder_count: Optional[int] = None
    # owner_id removed — dead free-text column; see DealCreate note.
    email_cc_alias: Optional[str] = None
    commit_to_deal: Optional[bool] = None
    # Not columns: the win/loss close reason for a `stage` change made through
    # PUT/PATCH (same rules as PATCH /deals/{id}/stage — closed_lost needs
    # one). Popped before the row is written; ignored without a stage change.
    reason: Optional[str] = None
    reason_detail: Optional[str] = None
    # Not a column either: a new AE or SDR on a live deal goes on its account and the account's other
    # live deals too (spec 45.5). False when the person chose "Only this deal".
    also_account: bool = True
    # The stage note a move into a stage that needs one has to carry (gtm.modules.deals.stage_notes.StageNoteIn).
    stage_note: Optional[dict[str, Any]] = None

    @field_validator("next_step_due_at", mode="before")
    @classmethod
    def strip_timezone(cls, v: Any) -> Optional[datetime]:
        return to_naive_utc(v)

    @field_validator("qualification")
    @classmethod
    def check_qualification(cls, v: Any) -> Any:
        return validate_qualification_payload(v)


# ── DealContact junction ─────────────────────────────────────────────────────

class DealContact(SQLModel, table=True):
    __tablename__ = "deal_contacts"

    deal_id: UUID = Field(foreign_key="deals.id", primary_key=True)
    contact_id: UUID = Field(foreign_key="contacts.id", primary_key=True)
    role: Optional[str] = None
    added_at: datetime = Field(default_factory=datetime.utcnow)
    # Who put them here by hand; empty for a sync's (and for rows from before this was kept, where a role someone chose says so).
    added_by_user_id: Optional[UUID] = Field(default=None, foreign_key="users.id")


class DealContactCreate(SQLModel):
    contact_id: UUID
    role: Optional[str] = None


class DealContactRead(SQLModel):
    deal_id: UUID
    contact_id: UUID
    role: Optional[str] = None
    added_at: datetime
    # Joined contact fields
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    email: Optional[str] = None
    title: Optional[str] = None
    persona: Optional[str] = None


@event.listens_for(Deal, "load")
def _qualification_as_object(deal: Deal, _context: object) -> None:
    """An array qualification loads as one object, so the classic paths (PATCH, tasks, flags) see the deal as it was and the
    next save writes an object back. Nothing here writes."""
    if isinstance(deal.qualification, list):
        set_committed_value(deal, "qualification", qualification_as_object(deal.qualification))

