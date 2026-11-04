"""How engagement is going on a deal, account or prospect: our side (the reps') and theirs (the client's)."""
from __future__ import annotations

import uuid
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from gtm.platform.types import UtcDatetime

State = Literal["engaged", "waiting_on_us", "cooling", "chasing", "gone_quiet", "not_started"]
Scope = Literal["deal", "account", "prospect"]


class EngagementTouch(BaseModel):
    at: UtcDatetime
    side: Literal["rep", "client"]
    channel: str = Field(description="email, call, meeting, calendar, linkedin or whatsapp.")
    kind: str = Field(description="email_sent, reply, call, conversation, meeting, no_show, calendar, linkedin or whatsapp.")
    label: str = Field(description='What happened: "Email sent", "Email from them", "Conversation", "Meeting held"…')
    detail: str | None = Field(description="What it said: the subject, the summary or the meeting's title.")
    who: str | None = Field(description="The teammate (our side) or the person at the client (theirs), when known.")


class EngagementMeeting(BaseModel):
    id: uuid.UUID
    title: str
    at: UtcDatetime


class EngagementBrief(BaseModel):
    state: State
    label: str = Field(description='The state in words: "Waiting on us".')
    reason: str = Field(description='Why: "No response in 3 weeks · 5 touches from us since".')
    last_rep: EngagementTouch | None
    last_client: EngagementTouch | None
    since_reply: int = Field(description="Our touches since they last engaged (all of ours, if they never have).")
    last_touch_at: UtcDatetime | None = Field(description="The latest touch on either side.")
    next_meeting: EngagementMeeting | None


class EngagementWeek(BaseModel):
    start: date = Field(description="The Monday the week starts on.")
    rep: int
    client: int
    meetings: int


class EngagementChannel(BaseModel):
    channel: str
    rep: int
    client: int


class EngagementPerson(BaseModel):
    id: uuid.UUID
    name: str
    title: str | None
    rep_touches: int = Field(description="Our touches with them, last 90 days.")
    responses: int = Field(description="Their emails, conversations and meetings, last 90 days.")
    last_response_at: UtcDatetime | None


class EngagementThresholds(BaseModel):
    engaged_days: int = Field(ge=1, le=90, description="They engaged within this many days: Engaged.")
    cooling_days: int = Field(ge=2, le=365, description="Up to this many days since they engaged: Cooling; longer is Chasing or Gone quiet.")
    rep_days: int = Field(ge=1, le=90, description="Our side counts as still reaching out within this many days.")
    reply_hours: int = Field(ge=1, le=240, description="They reached out and nobody on our side has for this long: Waiting on us.")

    @model_validator(mode="after")
    def _ordered(self) -> EngagementThresholds:
        if self.cooling_days <= self.engaged_days:
            raise ValueError("Cooling has to run longer than Engaged.")
        return self


class EngagementCount(BaseModel):
    state: State
    label: str
    count: int


class EngagementDetail(EngagementBrief):
    rep_30d: int
    client_30d: int
    rep_90d: int
    client_90d: int
    meetings_90d: int
    response_rate_90d: float | None = Field(description="Their responses per touch of ours over 90 days, at most 1; None without touches.")
    people_engaged_90d: int
    momentum: Literal["up", "down", "steady"] | None = Field(description="Their last four weeks against the four before.")
    topic: str | None = Field(description='What the latest touches are about, when they say: "POC moving forward", "POC", "Pricing", "Security or legal".')
    weeks: list[EngagementWeek] = Field(description="The last 12 weeks, oldest first.")
    channels: list[EngagementChannel] = Field(description="Last 90 days, by channel.")
    recent: list[EngagementTouch] = Field(description="The latest touches on both sides, newest first.")
    people: list[EngagementPerson] = Field(description="Their people with any touch in 90 days, most engaged first.")
    thresholds: EngagementThresholds
