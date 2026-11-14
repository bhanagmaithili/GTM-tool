"""The campaign funnel's answer: the same columns for every campaign, step and rep with channel."""
from __future__ import annotations

import datetime as dt
import uuid
from typing import Literal

from pydantic import BaseModel, Field

Measure = Literal["sent", "replies", "positive", "negative", "other", "meetings", "meetings_at_account"]


class FunnelRow(BaseModel):
    """One line of the funnel. Replies split into positive, negative and other, so the three add up to replies."""

    key: str = Field(description="What a click on a number sends back to the people list: the step or the rep and channel of this row.")
    label: str
    detail: str | None = None
    sent: int = Field(description="Emails and LinkedIn messages sent in the period.")
    replies: int
    positive: int
    negative: int
    other: int
    meetings: int = Field(description="Positive replies whose person has a meeting booked within the window after the reply.")
    meetings_at_account: int = Field(description="Positive replies with no meeting for them, but one created at their account.")
    dials: int
    connected: int
    uses_calls: bool = Field(description="False for a rep or step that never dials: shown as 'no calls', not a zero rate.")


class CampaignFunnelRow(FunnelRow):
    id: uuid.UUID
    active: int


class FunnelNote(BaseModel):
    replies: int
    classified: int = Field(description="Replies that came out positive or negative; the rest are other or not read yet.")
    meeting_window_days: int
    min_for_a_rate: int


class CampaignFunnel(BaseModel):
    campaigns: list[CampaignFunnelRow]
    total: FunnelRow
    note: FunnelNote


class CampaignDetail(BaseModel):
    id: uuid.UUID
    name: str
    total: FunnelRow
    steps: list[FunnelRow]
    reps: list[FunnelRow]
    note: FunnelNote


class FunnelPerson(BaseModel):
    enrollment_id: uuid.UUID
    contact_id: uuid.UUID
    name: str
    account_id: uuid.UUID | None
    account: str | None
    rep: str | None
    step: str | None
    at: dt.datetime | None
    outcome: str | None


class FunnelPeople(BaseModel):
    total: int
    people: list[FunnelPerson]
