"""What the Results tab sends and reads. Money keeps its own currency (cents or decimals); nothing is converted or added across currencies."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from gtm.modules.events.spend_schemas import SpendAmount
from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime


def _currency(value: str | None) -> str | None:
    value = (value or "").strip().upper()
    if not value:
        return None
    if not (len(value) == 3 and value.isascii() and value.isalpha()):
        raise ValueError("A currency is three letters, such as GBP, USD or INR.")
    return value


class Goals(BaseModel):
    meetings: int | None = Field(default=None, ge=0, le=100000)
    demos: int | None = Field(default=None, ge=0, le=100000)
    pipeline_amount: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    pipeline_currency: str | None = Field(default=None, description="Any three letters.")
    cost_target: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    cost_currency: str | None = Field(default=None, description="Any three letters.")

    _codes = field_validator("pipeline_currency", "cost_currency")(_currency)

    @model_validator(mode="after")
    def _amounts_need_a_currency(self) -> Goals:
        if self.pipeline_amount is not None and not self.pipeline_currency:
            raise ValueError("A pipeline goal needs a currency.")
        if self.cost_target is not None and not self.cost_currency:
            raise ValueError("A cost goal needs a currency.")
        return self


class GoalHistoryItem(BaseModel):
    id: uuid.UUID
    text: str
    by: PersonRef | None = None
    at: UtcDatetime


class GoalProgress(BaseModel):
    """One count against its goal. ``delta`` is actual minus goal, empty when there is no goal."""

    goal: int | None = None
    actual: int
    delta: int | None = None


class MoneyGoal(BaseModel):
    """A money goal in one currency, the actual in that same currency, and everything else that was seen kept apart."""

    goal_cents: int | None = None
    currency: str | None = None
    actual_cents: int | None = Field(default=None, description="The actual in the goal's currency only; empty with no goal.")
    delta_cents: int | None = None
    actual: list[SpendAmount] = Field(description="The actual in every currency it occurs in. Never summed across currencies.")


class Breakdown(BaseModel):
    key: str
    label: str
    count: int


class LeadsActual(BaseModel):
    total: int
    by_rating: list[Breakdown]
    by_end_status: list[Breakdown]


class DealsActual(BaseModel):
    count: int = Field(description="Deals the event's leads were converted to or linked to (one deal counted once, however many leads point at it).")
    without_amount: int
    amounts: list[SpendAmount] = Field(description="Deal amounts, one total per currency.")


class SpendActual(BaseModel):
    spend_lines: list[SpendAmount] = Field()
    approved_not_on_a_line: list[SpendAmount] = Field(description="Approved requests no spend line points at: the same money is never counted twice.")
    cost: list[SpendAmount] = Field(description="Spend lines plus approved requests not on a line, per currency.")
    pending: list[SpendAmount] = Field(description="Requests still waiting; not counted in cost.")
    cost_per_meeting: SpendAmount | None = Field(default=None, description="Only when all cost is in one currency and there is at least one meeting. Cents, rounded.")
    cost_per_meeting_by_currency: list[SpendAmount] = Field(default=[], description="Cost per meeting in each currency the cost was in (cents, rounded), whatever the mix; never converted. Empty without a meeting.")


class TierFigures(BaseModel):
    accounts: int
    replies: int
    meetings: int


class GroupRow(BaseModel):
    group: str
    label: str
    accounts: int
    replies: int
    meetings: int
    demos: int
    tier1: TierFigures | None = None


class UnmatchedScan(BaseModel):
    lead_id: uuid.UUID
    name: str
    domain: str | None = None
    person: str | None = None
    rating: str | None = None
    captured_at: UtcDatetime | None = None


class Unmatched(BaseModel):
    count: int
    items: list[UnmatchedScan]
    note: str = "Not in the CRM: ask Sourcing or an AE to add it."


class PreviousEdition(BaseModel):
    id: uuid.UUID
    name: str
    date_start: date | None = None


class ReviewedActuals(BaseModel):
    """What the CRM itself counts for the reviewed edition, shown beside the agent's own numbers so a disagreement is visible."""

    meetings: int
    demos: int
    leads: int
    deals: int
    pipeline: list[SpendAmount] = Field(description="Deal amounts, one total per currency.")
    cost: list[SpendAmount] = Field(description="Spend lines plus approved requests not on a line, per currency.")


class Lessons(BaseModel):
    previous: PreviousEdition | None = None
    status: str = Field("none", description="The last Show-lessons run: none, queued, running, succeeded or failed.")
    error: str | None = None
    asked_at: datetime | None = None
    summary: str | None = None
    recommendation: str | None = None
    vs_goal: dict[str, Any] = {}
    crm_actuals: ReviewedActuals | None = Field(default=None, description="The CRM's own count for the reviewed edition; only once a review is stored.")
    what_worked: list[str] = []
    what_didnt: list[str] = []
    reasons: list[str] = []
    next_year_notes: str | None = None


class Actuals(BaseModel):
    meetings: int = Field(description="Meetings tagged to the event, cancelled ones left out. Each meeting counts once.")
    meetings_held: int = Field(description="Of those, the ones marked completed.")
    demos: int = Field(description="Accounts (or, with none, leads) with a demo at the event: a lead whose outcome is demo scheduled or a demo meeting tagged to it. One per account.")
    leads: LeadsActual
    deals: DealsActual
    spend: SpendActual


class WebinarResults(BaseModel):
    has_source: bool = Field(description="False until the Zoom sync has brought in at least one registrant for this webinar: the tile then says 'No source yet'.")
    note: str | None = None
    registered: int = 0
    attended: int = 0
    attendance_rate_pct: int | None = Field(default=None, description="Attended as a whole percent of registered; none while nobody registered.")
    meetings_from_attendees: int = Field(default=0, description="Meetings tagged to the event with an account an attendee belongs to; each meeting counts once.")
    cost_per_attendee: list[SpendAmount] = Field(default_factory=list, description="Cost per attendee, one figure per currency; empty while nobody attended.")
    as_of: UtcDatetime | None = Field(default=None, description="When the Zoom connection last synced.")


class EventResults(BaseModel):
    event_id: uuid.UUID
    can_edit_goals: bool
    goals: Goals
    history: list[GoalHistoryItem]
    meetings: GoalProgress
    demos: GoalProgress
    pipeline: MoneyGoal
    cost: MoneyGoal
    actuals: Actuals
    groups: list[GroupRow]
    tier1_available: bool = Field( description="True once accounts carry an ABM tier; until then the Tier 1 column is not shown.")
    unmatched: Unmatched
    webinar: WebinarResults | None = Field(default=None, description="The webinar results tile (E50-2); only on a webinar event.")
    lessons: Lessons
    counting_note: str


class GoalsChange(Goals):
    """The whole set of goals as it should now be: a field left empty clears that goal."""

    model_config = {"extra": "forbid"}


ReviewRecommendation = Literal["repeat", "drop", "change"]
