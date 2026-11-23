from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from gtm.modules.engagement.schemas import EngagementDetail
from gtm.platform.schemas import FieldSource, PersonRef
from gtm.platform.types import UtcDatetime

AccountSort = Literal["recent", "icp_desc", "name_asc", "name_desc", "enriched_first", "unenriched_first", "updated", "intent_desc", "touched_asc", "touched_desc", "late_desc", "motion_asc", "motion_desc", "assigned_desc"]
OutreachStatus = Literal["late", "on_time", "not_started", "finished", "none"]
OutreachFilter = Literal["late", "on_time", "not_started", "finished", "none", "idle", "people_free"]


class AccountOutreach(BaseModel):
    status: OutreachStatus
    total: int = Field(description="Touches planned across everyone in a campaign here. Steps that can't run for someone aren't counted.")
    done: int
    late: int = Field(description="Past due by more than a working day, and not done.")
    positive: int = Field(description="People whose latest answer was positive, as on the People tab.")
    negative: int = Field(description="People whose latest answer was negative, as on the People tab.")
    people: int = Field(description="Everyone at the account, as on the People tab.")
    reached: int = Field(description="People touched at all, in a campaign or not, as on the People tab.")
    late_detail: str | None = Field(description='"2 calls, 1 LinkedIn task · oldest 4 days"')


class AccountListItem(BaseModel):
    id: uuid.UUID
    name: str
    domain: str
    domain_unresolved: bool
    industry: str | None
    headquarters: str | None
    employee_count: int | None
    funding_stage: str | None
    icp_tier: str | None
    account_status: str | None = Field(description="A person's decision (not_a_fit, dnd, reach_out_later, cold) if there is one. Otherwise worked out each time: customer, meeting_booked, in_pipeline, meeting_done or in_progress. None with nothing to go on.")
    disposition: str | None
    recommended_outreach_lane: str | None
    priority_tag: str | None
    motion: str | None = Field(default=None, description="The Sales motion: M1, M2 or M4. None until set (Approve carries it from sourcing; a person may change it).")
    motion_label: str | None = Field(default=None, description="'M1 Enterprise' and so on.")
    abm_tier: str | None = Field(default=None, description="The ABM tier (tier_1, tier_2, tier_3) marketing set; None when not on the hunt list. Read only here.")
    events: list[str]
    lead_origin: str | None
    marketing_channel: str | None = Field(description="The marketing channel it came from, as stored: a key, or key:option.")
    marketing_attribution: dict[str, str] | None = Field(None, description="Campaign, asset and UTM fields of the first lead that brought it in.")
    shared: bool = Field(description="A regular account that is also in Marketing Inbound, where its own marketing AE and SDR work it.")
    owner: PersonRef | None = Field(description="The AE; in the Marketing Inbound list (origin=marketing), a shared account's marketing AE.")
    sdr: PersonRef | None = Field(description="The SDR; in the Marketing Inbound list, a shared account's marketing SDR.")
    prospect_count: int
    assigned_at: UtcDatetime | None = Field(default=None, description="When the current AE or SDR was assigned; None when it was assigned before this was recorded or nobody owns it.")
    enriched_at: UtcDatetime | None
    created_at: UtcDatetime
    updated_at: UtcDatetime
    icp_score: int | None = Field(description="The old scorer's fit, 0-100. Sourcing 1's fit is sourcing_fit.")
    sourcing_tier: str | None = Field(description="Sourcing 1's tier, A, B or C, from its latest run on the account.")
    sourcing_fit: int | None = Field(description="Sourcing 1's ICP fit, 0-10.")
    agent_intent_score: int | None = Field(description="Intent 1's latest score, 0-10; 6 or more is high intent. None until it has checked the account.")
    agent_intent_trend: str | None
    high_intent_title: str | None = Field(description="The open high-intent alert on the account, if there is one.")
    intent_score: int | None = Field(description="Recotap's intent score, 1-100: one input to Intent 1, not its answer. None until Recotap scores the account.")
    intent: Literal["hot", "warm", "cold"] | None
    journey_stage: str | None = Field(description="Recotap journey stage (a live deal's stage first).")
    last_touch_at: UtcDatetime | None = Field(description="The team's latest call, email, LinkedIn or WhatsApp touch or meeting.")
    outreach: AccountOutreach | None = Field(default=None, description="How its campaigns are going and how people answered. On the list only, and None with nobody in a campaign or ever reached.")
    held_for_rep_data: bool = Field(default=False, description="The migration's prospecting is holding it until its rep's data is in (spec 31.17).")
    is_customer: bool = Field(default=False, description="A live deal is at Closed Won. Worked out from the deals, not a status.")


class JourneyCount(BaseModel):
    stage: str
    count: int


class AccountSummary(BaseModel):
    total: int
    hot: int
    warm: int
    engaged: int
    unresolved_domains: int
    unenriched: int
    prospects: int
    intent_hot: int
    intent_warm: int
    journey: list[JourneyCount]
    never_touched: int
    researched: int = Field(description="The AI research has run on them.")
    target: int = Field(description="Verdict Target: the research's, else the imported file's.")
    watch: int = Field(description="Verdict Watch.")
    tier_a: int = Field(description="Sourcing 1 put them in tier A.")
    tier_b: int = Field(description="Sourcing 1 put them in tier B.")
    intent_high: int = Field(description="Intent 1's latest score is 6 or more.")
    outreach_late: int = Field(description="A campaign step is more than a working day past due and not done.")
    outreach_on_time: int = Field(description="In a campaign, with nothing overdue.")
    outreach_none: int = Field(description="Nobody here is in a campaign.")


class AccountDetail(AccountListItem):
    additional_domains: list[str]
    vertical: str | None
    region: str | None
    ownership_stage: str | None
    description: str | None
    tech_stack: list[str]
    account_thesis: str | None
    why_now: str | None
    beacon_angle: str | None
    outbound_summary: str | None
    rep_feedback: str | None
    pe_investors: str | None
    vc_investors: str | None
    strategic_investors: str | None
    account_status_reason: str | None
    use_case: list[str]
    marketing_owner: PersonRef | None = Field(description="A shared account's marketing AE (owner and sdr are its sourcing pair here).")
    marketing_sdr: PersonRef | None = Field(description="A shared account's marketing SDR.")
    created_by_name: str | None
    deal_count: int
    provenance: dict[str, FieldSource]
    version: int


class AccountPatch(BaseModel):
    """Fields the rebuilt record page edits directly.

    Status, owners and domains still go through the legacy endpoints, which
    carry side effects (sequence stops, prospect cascades) not yet ported.
    """

    model_config = ConfigDict(extra="forbid")

    version: int = Field(description="The version the edit was based on; a mismatch answers 409.")
    name: str | None = Field(default=None, min_length=1, max_length=200)
    industry: str | None = None
    vertical: str | None = None
    employee_count: int | None = Field(default=None, ge=0)
    region: str | None = None
    headquarters: str | None = None
    funding_stage: str | None = None
    ownership_stage: str | None = None
    description: str | None = None
    account_thesis: str | None = None
    why_now: str | None = None
    beacon_angle: str | None = None
    outbound_summary: str | None = None
    rep_feedback: str | None = None
    pe_investors: str | None = None
    vc_investors: str | None = None
    strategic_investors: str | None = None
    disposition: str | None = None
    recommended_outreach_lane: str | None = None
    priority_tag: str | None = None
    use_case: list[str] | None = None


class MotionChangeIn(BaseModel):
    """A person's change of the account's Sales motion."""

    model_config = ConfigDict(extra="forbid")

    motion: Literal["M1", "M2", "M4"] | None = Field(description="None clears it.")
    reason: str | None = Field(default=None, max_length=500)


class Option(BaseModel):
    value: str
    label: str


class AccountOptions(BaseModel):
    statuses: list[Option]
    tiers: list[Option]
    dispositions: list[Option]
    lanes: list[Option]
    events: list[str]
    journey_stages: list[str]
    quiet_after_days: int = Field(description="An account nobody has touched for this long has gone quiet.")
    continents: list[Option] = Field(description="Headquarters continents the list filters by, plus Other for unrecognised countries.")
    verdicts: list[Option]
    opportunity_fields: list[Option] = Field(description="Labels for the opportunity details' fields, as History shows them.")
    motions: list[Option] = Field(default=[], description="The Sales motions an account may carry, with their labels.")


class CommitteeMember(BaseModel):
    id: uuid.UUID
    name: str
    title: str | None
    seniority: str | None
    rep_touches: int = Field(description="Our emails, calls, messages and meetings with them, ever.")
    responses: int = Field(description="Their emails, conversations, messages and meetings, ever.")
    last_touch_at: UtcDatetime | None = Field(description="The latest touch either way.")
    last_response_at: UtcDatetime | None
    sequence_status: str | None


class CommitteeRole(BaseModel):
    """One buying role, as Prospecting 1 sets it or else from the persona picklist, with the account's prospects in it."""

    persona: str
    label: str
    hint: str | None
    people: list[CommitteeMember]


class Relationship(BaseModel):
    """A teammate who knows the account, by how recently and often they've been in touch with it, either way."""

    person: PersonRef | None
    touches: int
    last_at: UtcDatetime


class AccountEngagement(BaseModel):
    engagement: EngagementDetail = Field(description="How it's going: the same model as the board and the deal.")
    committee: list[CommitteeRole]
    missing_roles: list[str] = Field(description="The roles every account needs, an economic buyer and a champion, with nobody in them yet.")
    prospects: int = Field(description="Everyone at the account, as the People tab lists them, rejected people included.")
    rejected: int = Field(default=0, description="Of those, the ones rejected or suppressed: they aren't in the committee.")
    untouched: int = Field(description="Prospects nobody on our side has emailed, called, messaged or met yet.")
    relationships: list[Relationship]


class RecotapIntent(BaseModel):
    """Recotap's read of the account, merged across its domains."""

    score: int | None = Field(description="0-100; None until Recotap scores the account.")
    engagement: Literal["hot", "warm", "cold"] | None
    journey_stage: str | None = Field(description="Where the account is: a live deal's stage when there is one, else Recotap's.")
    journey_source: Literal["crm", "recotap"] | None
    recotap_stage: str | None
    icp_fit: str | None
    website: int | None
    g2: int | None
    bombora: int | None
    advertising: int | None
    last_activity_at: UtcDatetime | None
    synced_at: UtcDatetime | None
    sample: bool = Field(description="Generated sandbox data, not Recotap's.")


class IntentSignalNote(BaseModel):
    """One thing seen about the company: by Intent 1, or by the sweep and Sales Navigator that feed it."""

    id: uuid.UUID
    polarity: str
    source: str
    type: str | None
    detail: str | None
    date: str | None
    url: str | None
    strength: str | None
    acted_on_at: UtcDatetime | None = None


class IntentAlertNote(BaseModel):
    title: str
    kind: str | None
    why_now: str | None
    next_step: str | None


class AgentIntent(BaseModel):
    """Intent 1's read of the account."""

    score: int | None = Field(description="0-10; None until it has scored the account.")
    trend: str | None
    checked_at: UtcDatetime | None
    high: bool = Field(description="A score of 6 or more.")
    alert: IntentAlertNote | None = Field(description="The open high-intent alert, if there is one.")
    signals: list[IntentSignalNote]


class WarmIntroPerson(BaseModel):
    id: uuid.UUID
    name: str
    title: str | None


class WarmIntro(BaseModel):
    """A path in through one of Beacon's angel investors."""

    id: uuid.UUID
    through: str
    through_role: str | None
    through_linkedin: str | None
    to: WarmIntroPerson
    strength: int = Field(description="1 (weak) to 5 (strong).")
    path: str | None
    why: str | None
    approach: str | None


class AccountSignals(BaseModel):
    intent: AgentIntent | None
    recotap: RecotapIntent | None = Field(description="An input to Intent 1, not its answer.")
    warm_intros: list[WarmIntro]
