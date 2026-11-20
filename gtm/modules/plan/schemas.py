"""The plan's numbers as the Head of Sales edits them, and each person's scorecard as the CRM measures it."""
from __future__ import annotations

import uuid
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime

Outcome = Literal["qualified", "not_qualified", "no_show"]
PlanRole = Literal["sdr", "ae"]
# The plan's test for a qualified meeting, from the comp plan and the BDR Training Manual.
CHECKS = ("vp_attended", "economic_buyer", "pain", "timeline", "roi")


class PlanMotion(BaseModel):
    key: str = Field(min_length=1, max_length=8, description="M1, M2, M4…")
    label: str = Field(min_length=1, max_length=60)
    points: int = Field(ge=0, le=20, description="Points a qualified meeting at this kind of account earns.")


class PlanSdrActivity(BaseModel):
    touches: int = Field(1200, ge=0, description="Emails, calls and LinkedIn touches a month.")
    dials: int = Field(800, ge=0, description="Call dials a month.")
    qualified_meetings: int = Field(10, ge=0, description="Qualified meetings held a month.")


class PlanSdrRules(BaseModel):
    monthly_points: int = Field(15, ge=1)
    ramp_points: int = Field(10, ge=0, description="The quota in a new SDR's ramp month(s).")
    ramp_months: int = Field(1, ge=0, le=12)
    reearn_months: int = Field(6, ge=1, le=24, description="How soon an account can earn points again when nothing came of it.")
    bands: list[int] = Field([20, 70, 100], description="Attainment lines for the month, in percent.")
    quarter_bands: list[int] = Field([100, 200], description="Attainment lines for the quarter, in percent.")
    activity_gate: int = Field(80, ge=0, le=100, description="Percent of the activity targets needed for the month to count.")
    activity: PlanSdrActivity = PlanSdrActivity()


class PlanAeRamp(BaseModel):
    no_quota_months: int = Field(3, ge=0, le=12)
    ramp_quarter_quota: float = Field(175000, ge=0, description="The quota for the quarter after the no-quota months.")


class PlanAeActivity(BaseModel):
    qualified_first_meetings: int = Field(16, ge=0)
    self_sourced_meetings: int = Field(4, ge=0, description="Of the qualified first meetings, how many the AE sourced.")
    roi_reviews: int = Field(3, ge=0)


class PlanAePipeline(BaseModel):
    coverage: float = Field(3, ge=0, description="Open qualified pipeline as a multiple of next quarter's quota.")
    new_qualified_monthly: float = Field(400000, ge=0, description="New qualified pipeline a month, in USD.")


class PlanAeRules(BaseModel):
    annual_quota: float = Field(1400000, ge=0)
    quarter_quotas: list[float] = Field([280000, 350000, 350000, 420000], min_length=4, max_length=4)
    ramp: PlanAeRamp = PlanAeRamp()
    gates: list[int] = Field([40, 70, 100, 200], description="Attainment lines for the year, in percent.")
    activity_gate: int = Field(80, ge=0, le=100)
    activity: PlanAeActivity = PlanAeActivity()
    follow_up_hours: int = Field(24, ge=1, le=168, description="How soon after a meeting its deal must be updated.")
    pipeline: PlanAePipeline = PlanAePipeline()


class PlanSettings(BaseModel):
    """Every number the plan uses; nothing about it is hard-coded."""

    fiscal_year_start_month: int = Field(1, ge=1, le=12)
    motions: list[PlanMotion] = Field(
        default_factory=lambda: [PlanMotion(key="M1", label="M1 Enterprise", points=2), PlanMotion(key="M2", label="M2 Mid-market & SMB", points=1),
                                 PlanMotion(key="M4", label="M4 Support", points=1)], min_length=1)  # fmt: skip
    sdr: PlanSdrRules = PlanSdrRules()
    ae: PlanAeRules = PlanAeRules()
    qualify_within_days: int = Field(3, ge=1, le=30, description="Business days the AE has to mark a first meeting.")
    qualify_cutoff_days: int = Field(5, ge=1, le=30, description="After this many business days an unmarked meeting earns nothing.")
    stall_days: int = Field(30, ge=1, le=365, description="Days without stage progress before a deal goes to review.")
    gate_rule: Literal["each", "average"] = Field("each", description="Each target at the gate, or their average.")
    qualified_stages: list[str] = Field(["qualified_lead", "poc_agreed", "poc_wip", "poc_done", "commercial_negotiation", "msa_review"],
                                        description="Stages that count as qualified pipeline.")  # fmt: skip
    converted_stages: list[str] = Field(["poc_agreed", "poc_wip", "poc_done", "commercial_negotiation", "msa_review", "closed_won"],
                                        description="Reaching one of these counts a first meeting as qualified (it became a POC).")  # fmt: skip
    won_stage: str = "closed_won"
    fx_to_usd: dict[str, float] = Field({"USD": 1.0, "GBP": 1.27, "EUR": 1.08, "INR": 0.012}, description="Rates for counting other currencies.")

    @field_validator("motions")
    @classmethod
    def _distinct(cls, motions: list[PlanMotion]) -> list[PlanMotion]:
        if len({m.key for m in motions}) != len(motions):
            raise ValueError("Each motion needs its own key.")
        return motions

    @model_validator(mode="after")
    def _cutoff_after_target(self) -> PlanSettings:
        if self.qualify_cutoff_days < self.qualify_within_days:
            raise ValueError("The cutoff can't come before the AE's own deadline.")
        return self

    def points_for(self, motion: str | None) -> int | None:
        return next((m.points for m in self.motions if m.key == motion), None)


class PlanVersion(BaseModel):
    id: uuid.UUID
    effective_from: date
    note: str | None
    created_by: PersonRef | None
    created_at: UtcDatetime


class PlanPerson(BaseModel):
    user: PersonRef
    role: str = Field(description="Their CRM role.")
    plan_role: PlanRole | None = Field(description="How the plan measures them; none when they aren't on it.")
    starts_on: date | None = Field(description="When their ramp started; none for someone past ramp.")
    active: bool


QuotaKind = Literal["ae_closure", "sdr_points"]


class PlanQuota(BaseModel):
    """One quota row: an AE's closure quota for a quarter, or an SDR's points for a month; for the whole role or one person."""

    id: uuid.UUID
    kind: QuotaKind
    period_start: date
    amount: float
    note: str | None
    person: PersonRef | None = Field(description="Empty: it applies to everyone in the role.")


class PlanQuotaIn(BaseModel):
    kind: QuotaKind
    period_start: date = Field(description="The first day of the quarter (AE) or month (SDR).")
    user_id: uuid.UUID | None = Field(None, description="Empty: everyone in the role. A person's own row wins, and covers their ramp.")
    amount: float | None = Field(None, ge=0, description="Empty clears the row.")
    note: str | None = Field(None, max_length=500)


class PlanView(BaseModel):
    settings: PlanSettings
    quotas: list[PlanQuota]
    version: PlanVersion | None
    versions: list[PlanVersion]
    people: list[PlanPerson]
    can_edit: bool


class PlanUpdate(BaseModel):
    settings: PlanSettings
    effective_from: date = Field(description="The first day these numbers apply.")
    note: str | None = Field(None, max_length=500)


class PlanPersonUpdate(BaseModel):
    user_id: uuid.UUID
    plan_role: PlanRole | None
    starts_on: date | None = None


class QualificationIn(BaseModel):
    outcome: Outcome
    motion: str | None = Field(None, max_length=8)
    checks: dict[str, bool] = Field(default_factory=dict, description=f"Keys: {', '.join(CHECKS)}.")
    note: str | None = Field(None, max_length=2000)


class QualificationRead(BaseModel):
    outcome: Outcome
    motion: str | None
    checks: dict[str, bool]
    note: str | None
    decided_by: PersonRef | None
    decided_at: UtcDatetime


class PlanRecord(BaseModel):
    """An account or deal as a plan row links to it."""

    id: uuid.UUID
    name: str


class FirstMeeting(BaseModel):
    """A held first meeting with an account, and where it stands for the plan."""

    meeting_id: uuid.UUID
    title: str
    at: UtcDatetime
    account: PlanRecord
    deal: PlanRecord | None
    ae: PersonRef | None = Field(description="Who decides: the deal's AE, else the account's.")
    sdr: PersonRef | None = Field(description="Who gets the points: the deal's SDR, else the account's.")
    status: Literal["qualified", "converted", "not_qualified", "no_show", "waiting", "lapsed"] = Field(
        description="converted: never marked, but its deal reached a POC; lapsed: not marked within the cutoff.")
    motion: str | None
    points: int | None = Field(description="What it earns the SDR; none while the motion isn't set.")
    counted: bool = Field(description="It counts for the plan: qualified, outbound, and the account's first in its window.")
    inbound: bool = Field(description="A marketing lead: it goes to the AE and earns the SDR nothing.")
    due: date = Field(description="The AE's own deadline to mark it.")
    cutoff: date = Field(description="After this, an unmarked meeting earns nothing.")
    qualification: QualificationRead | None


class RoiReviewIn(BaseModel):
    roi_review: bool


class FirstMeetingDetail(BaseModel):
    """The qualification panel on a meeting: whether it's a first meeting, and the AE's call on it."""

    first_meeting: FirstMeeting | None = Field(description="None when the meeting isn't a held first meeting with an account.")
    motions: list[PlanMotion]
    can_decide: bool
    vp_attended_hint: bool | None = Field(description="Whether someone at VP level or above was on the invite, when known.")
    suggested_motion: str | None = Field(None, description="The account's motion from the ICP check, to pre-select; the AE confirms.")


class Measure(BaseModel):
    """One number against its target."""

    key: str
    label: str
    value: float
    target: float | None
    percent: float | None
    unit: Literal["count", "usd", "percent", "ratio"] = "count"
    tracked: bool = Field(True, description="False when the CRM can't measure it yet.")
    help: str = Field("", description="What the figure counts, for its hover text.")


Period = Literal["month", "quarter"]


class SdrCard(BaseModel):
    period: Period
    window_start: date = Field(description="The first day the card counts: its month's, or its quarter's.")
    window_end: date = Field(description="The last day of that month or quarter (inclusive), even when it has not come yet.")
    month_label: str
    points: int
    pending_points: int = Field(description="Points waiting on the AE's call this month, at the account's motion.")
    quarter_pending_points: int = Field(description="The same for the quarter.")
    pending_meetings: int = Field(description="First meetings waiting on the AE's call this month: the figure the list behind it shows.")
    quarter_pending_meetings: int = Field(description="The same for the quarter.")
    quota: int
    attainment: float
    band: int | None = Field(description="The highest attainment line reached this month.")
    expected_by_now: float = Field(description="Points on pace for today.")
    quarter_label: str
    quarter_points: int
    quarter_quota: int
    quarter_attainment: float
    activity: list[Measure] = Field(description="For the period asked for: the month, or the quarter at three months of targets.")
    gate_met: bool
    ramp: bool
    meetings: list[FirstMeeting]


class AeDeal(BaseModel):
    id: uuid.UUID
    name: str
    account: str | None
    acv_usd: float
    won_on: date | None
    founder_role: str | None


class HeldMeeting(BaseModel):
    """A held client meeting of an AE's, so an ROI review can be marked."""

    id: uuid.UUID
    title: str
    at: UtcDatetime
    account: str | None
    roi_review: bool


class PipelineBucket(BaseModel):
    """Open qualified pipeline closing in one window: this quarter, next quarter, later, with no close date, or already past."""

    key: Literal["this", "next", "later", "unscheduled", "past"]
    label: str
    amount: float
    deals: int


class AeCard(BaseModel):
    period: Period
    window_start: date = Field(description="The first day the card counts: its month's, or its quarter's.")
    window_end: date = Field(description="The last day of that month or quarter (inclusive), even when it has not come yet.")
    quarter_label: str
    year_label: str
    month_label: str
    quarter_booked: float
    quarter_quota: float
    quarter_attainment: float | None
    year_booked: float
    year_quota: float
    year_attainment: float | None
    gate: int | None = Field(description="The highest attainment line reached this year.")
    next_gate: int | None
    activity: list[Measure]
    pipeline: list[Measure]
    gate_met: bool
    ramp: str | None = Field(description="Where a new AE is in ramp, if they are.")
    won: list[AeDeal]
    quarter_won: list[AeDeal] = Field(description="Deals won in the quarter that count toward quota, newest first.")
    won_without_amount: int = Field(description="Deals won in the quarter that carry no amount, so they count as nothing.")
    next_quarter_label: str
    next_quarter_quota: float
    pipeline_needed: float = Field(description="The coverage multiple times next quarter's quota.")
    open_pipeline: float = Field(description="Qualified pipeline whose close date is next quarter.")
    still_to_close: float = Field(description="This quarter's quota less what has closed so far.")
    pipeline_buckets: list[PipelineBucket] = Field(description="Open qualified pipeline by close date: this quarter, next quarter, later, no close date, already past.")
    held: list[HeldMeeting] = Field(description="Held client meetings in the period, newest first, so an ROI review can be marked.")
    waiting: list[FirstMeeting] = Field(description="First meetings waiting on this AE's call.")


class Scorecard(BaseModel):
    person: PersonRef
    start_date_needed: bool = Field(description="On the plan with no start date: ramp can't be told until one is set.")
    plan_role: PlanRole | None
    sdr: SdrCard | None
    ae: AeCard | None


class TeamPlan(BaseModel):
    showing: Period
    month_label: str
    quarter_label: str
    cards: list[Scorecard]
    waiting: list[FirstMeeting] = Field(description="Every first meeting still waiting on an AE's call.")


class DealCredit(BaseModel):
    """How a deal counts toward the AE's quota. A field left out stays as it is."""

    first_year_acv: float | None = Field(None, ge=0, description="Leave empty to count the deal value.")
    founder_role: Literal["sourced", "closed"] | None = Field(None, description="Only admins and the Head of Sales set this.")


class AttainmentDeal(BaseModel):
    id: uuid.UUID
    name: str
    account: str | None
    amount: float = Field(description="First-year ACV in USD.")
    stage: str | None = Field(description="The stage's label, for an open deal.")
    on: date | None = Field(description="Won on, or the expected close date of an open deal.")


class AttainmentRow(BaseModel):
    person: PersonRef
    quota: float
    closed: float = Field(description="First-year ACV won in the quarter, USD.")
    attainment: float | None = Field(description="Closed as a percent of quota.")
    pipeline: float | None = Field(description="Open qualified pipeline today, USD; empty for a past quarter.")
    pipeline_goal: float = Field(description="The quota times the plan's coverage multiple.")
    coverage: float | None = Field(description="Pipeline as a percent of the pipeline goal.")
    ramp: str | None
    won: list[AttainmentDeal]
    open: list[AttainmentDeal]


class Attainment(BaseModel):
    quarter_label: str
    starts: date
    ends: date
    offset: int
    current: bool
    past: bool
    coverage_multiple: float
    qualified_stages: list[str]
    quota: float
    closed: float
    attainment: float | None
    pipeline: float | None
    pipeline_goal: float
    coverage: float | None
    rows: list[AttainmentRow]
