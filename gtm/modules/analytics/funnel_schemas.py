"""The campaign funnel's answer: the same columns for every campaign, step and rep with channel."""
from __future__ import annotations

import datetime as dt
import uuid
from typing import Literal

from pydantic import BaseModel, Field

from gtm.modules.analytics.journey_schemas import DraftsWaiting

Measure = Literal["sent", "reached", "active", "replies", "positive", "negative", "other", "meetings", "meetings_at_account"]


class FunnelRow(BaseModel):
    """One line of the funnel. Replies split into positive, negative and other, so the three add up to replies."""

    key: str = Field(description="What a click on a number sends back to the people list: the step or the rep and channel of this row.")
    label: str
    detail: str | None = None
    sent: int = Field(description="Every touch of the campaign in the period: emails, calls made, LinkedIn requests and messages, and by-hand touches.")
    replies: int
    positive: int
    negative: int
    other: int
    meetings: int = Field(description="Positive replies whose person has a meeting booked within the window after the reply.")
    meetings_at_account: int = Field(description="Positive replies with no meeting for them, but one created at their account.")
    dials: int
    connected: int
    uses_calls: bool = Field(description="False for a rep or step that never dials: shown as 'no calls', not a zero rate.")
    bounced: int = Field(0, description="Emails of the campaign that bounced in the period: a sub-label on the Email row, not part of sent.")
    reached: int = Field(0, description="Different people touched in the period (any email, call or LinkedIn touch of the campaign), plus anyone who answered it, so replies are never above it.")


class CampaignFunnelRow(FunnelRow):
    id: uuid.UUID
    active: int


class FunnelNote(BaseModel):
    replies: int
    classified: int = Field(description="Replies that came out positive or negative; the rest are other or not read yet.")
    meeting_window_days: int
    min_for_a_rate: int


class NoCampaignMeeting(BaseModel):
    id: uuid.UUID
    title: str | None
    account: str | None
    account_id: uuid.UUID | None
    scheduled_at: dt.datetime | None
    booked_at: dt.datetime | None


class NoCampaignMeetings(BaseModel):
    total: int
    meetings: list[NoCampaignMeeting]


class FunnelStrip(BaseModel):
    """The operational line above the table: what waits on people."""

    drafts_waiting: int
    drafts_by_rep: list[DraftsWaiting]
    inboxes: int
    manual_linkedin: int = Field(description="LinkedIn steps the rep has to do by hand.")


class CampaignFunnel(BaseModel):
    campaigns: list[CampaignFunnelRow]
    total: FunnelRow
    note: FunnelNote
    no_campaign: FunnelRow | None = Field(None, description="Meetings booked in the period that no campaign reply led to (meetings only). None when a rep filter is on.")
    strip: FunnelStrip | None = None


class CampaignDetail(BaseModel):
    id: uuid.UUID
    name: str
    total: FunnelRow
    steps: list[FunnelRow]
    reps: list[FunnelRow]
    note: FunnelNote


class ChannelLine(FunnelRow):
    """A row opened by channel, or a channel opened by rep. Same columns as the row above, and the lines add up to it."""

    channel: str | None = Field(description="None is what has no channel recorded.")
    note: str | None = Field(None, description="Calls: how many connected. LinkedIn connect: how many were accepted and how many still wait.")
    answered: list[str] = Field(default_factory=list, description="How replies answered when that is not how the campaign reached the person, e.g. '2 · reached by email / answered by call'. Labels only: the line's numbers are unchanged.")
    reps: list[ChannelLine] = Field(default_factory=list, description="The channel by rep. Empty for a rep line, and for someone who only sees their own campaigns.")


class Breakup(BaseModel):
    parent: str = Field(description="What was asked for: '<campaign id or all>~<row key>'.")
    channels: list[ChannelLine]


class CampaignBreakups(BaseModel):
    breakups: list[Breakup]
    rep_level: bool = Field(description="False for someone who only sees their own campaigns: channels, no reps.")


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
    designation: str | None = None  # the person's job title (R4.7)
    source: str | None = None  # Email, LinkedIn or Phone: the channel of the last touch before their reply (replies and meetings only)
    reply_at: dt.datetime | None = None  # when they answered
    meeting_id: uuid.UUID | None = None  # the meeting that followed the reply, derived (nothing stored)
    meeting_at: dt.datetime | None = None


class FunnelPeople(BaseModel):
    total: int
    people: list[FunnelPerson]
