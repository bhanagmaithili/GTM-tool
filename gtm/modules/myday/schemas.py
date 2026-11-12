from __future__ import annotations

import uuid
from datetime import date

from pydantic import BaseModel, Field

from gtm.modules.inbox.schemas import InboxItem
from gtm.modules.plan.schemas import FirstMeeting
from gtm.modules.tasks.schemas import TaskItem
from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime


class Ref(BaseModel):
    id: uuid.UUID
    name: str


class Callable(BaseModel):
    """A prospect with what's needed to call them from the list."""

    id: uuid.UUID
    name: str
    title: str | None
    account: Ref | None
    phone: str | None
    email: str | None
    linkedin_url: str | None
    timezone: str | None
    timezone_source: str | None = Field(None, description="verified, inferred or fallback (spec 53.6). A fallback is Time zone unknown, and never blocks a call.")
    status: str | None
    sequence_status: str | None
    linkedin_status: str | None
    last_disposition: str | None


class FollowUp(BaseModel):
    """A callback or follow-up you set on a prospect, now due."""

    prospect: Callable
    due_at: UtcDatetime
    note: str | None = Field(description="Your notes from the last call.")


class Meeting(BaseModel):
    id: uuid.UUID
    title: str
    at: UtcDatetime
    status: str | None
    meeting_type: str | None
    call_level: str | None
    account: Ref | None
    deal: Ref | None
    url: str | None
    has_brief: bool = Field(description="The Deal Assistant has written a brief on this meeting's deal.")


class DealAttention(BaseModel):
    """One of your open deals that needs a move."""

    id: uuid.UUID
    name: str
    account: Ref | None
    stage: str
    value: float | None
    currency: str
    reasons: list[str] = Field(description="waiting_on_us, next_step_overdue, no_next_step, no_contact, stalled, no_touch")
    next_step: str | None
    next_step_due_at: UtcDatetime | None
    days_in_stage: int


class CloseDate(BaseModel):
    """One of your open deals whose close date has passed, or that is in a stage with a close date and has none."""

    id: uuid.UUID
    name: str
    account: Ref | None
    stage: str
    stage_label: str
    value: float | None
    currency: str
    close_date: date | None = Field(description="The real close date (the forecast's), not the date of meeting.")


class NewLead(BaseModel):
    """A marketing account handed to you that nobody on it has been touched since."""

    account: Ref
    channel: str | None
    assigned_at: UtcDatetime
    due_at: UtcDatetime = Field(description="When the pickup window (24 hours) runs out.")
    prospects: list[Callable]


class Reply(BaseModel):
    """A prospect wrote back and you haven't touched them since."""

    activity_id: uuid.UUID
    prospect: Callable
    subject: str | None
    snippet: str | None
    at: UtcDatetime
    category: str | None = Field(None, description="What the Reply Agent says this reply is, for a campaign reply it has read.")
    summary: str | None = Field(None, description="The Reply Agent's summary of it.")
    on_review_send: bool = Field(False, description="Review & send has this reply waiting for your decision.")
    message_id: str | None = Field(None, description="Their email's Message-ID, so your answer lands in the same conversation.")
    thread_id: str | None = Field(None, description="Gmail's thread, when it came to your own mailbox. Another mailbox's thread can't be used.")


class Suggestion(BaseModel):
    """A decision the CRM is asking you for, e.g. create a deal for a booked meeting."""

    notification_id: uuid.UUID
    type: str
    title: str
    body: str | None
    prospect_id: uuid.UUID | None
    at: UtcDatetime
    has_open_deal: bool = Field(False, description="They already have an open deal, so accepting opens it rather than creating one.")


class DayCounts(BaseModel):
    overdue: int
    due_today: int
    meetings: int
    upcoming_week: int = Field(description="Tasks, steps and follow-ups due later this week.")


class PersonOverdue(BaseModel):
    person_id: uuid.UUID
    overdue: int = Field(description="Tasks, steps and follow-ups past due, as that person's My day counts them.")


class DueCount(BaseModel):
    """The badge on My day: how many items "Do now" lists."""

    due_now: int


class CatchUp(BaseModel):
    """Work overdue by more than a week: kept out of today's list so it doesn't bury it, but not dropped."""

    tasks: int
    followups: int
    oldest: UtcDatetime | None


class MyDay(BaseModel):
    """Everything that's yours to do today, in one place, in your time zone."""

    person: PersonRef
    date: date
    followups: list[FollowUp]
    tasks: list[TaskItem] = Field(description="Tasks and sequence steps due today or overdue by up to a week.")
    meetings: list[Meeting]
    to_close: list[Meeting] = Field(description="Your meetings from the last six weeks with no outcome logged, until you say what happened.")
    to_link: list[Meeting] = Field([], description="Your meetings with no account whose title sounds like a sale, from the last two weeks and the next seven days: link them to count them.")
    first_meetings: list[FirstMeeting] = Field(
        description="Held first meetings waiting on your call for the sales plan (you're their AE), oldest first: qualified or not decides the SDR's points.")
    deals: list[DealAttention]
    close_dates: list[CloseDate] = Field(
        description="Your deals the forecast can't place: the close date has passed, or there's none in a stage that has one. Oldest first.")
    new_leads: list[NewLead]
    replies: list[Reply]
    suggestions: list[Suggestion]
    inbox: list[InboxItem] = Field(
        description="Your inbox's Needs action, open and under two weeks old, apart from what My day lists itself (follow-ups, next steps, suggested deals)."
        " Private: empty when an admin opens someone else's day.")
    catch_up: CatchUp
    counts: DayCounts
