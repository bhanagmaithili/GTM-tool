from __future__ import annotations

import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field

from gtm.modules.meetings.levels import LevelSuggestion, Seniority
from gtm.platform.picklists import PicklistOption
from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime

MeetingView = Literal["upcoming", "needs_outcome", "past"]


class MeetingAccount(BaseModel):
    id: uuid.UUID
    name: str
    domain: str | None


class MeetingDeal(BaseModel):
    id: uuid.UUID
    name: str
    stage: str | None


class MeetingAttendee(BaseModel):
    name: str | None
    email: str | None
    title: str | None = Field(description="From the invite, else from the matching prospect.")
    internal: bool
    organizer: bool
    seniority: Seniority | None
    prospect_id: uuid.UUID | None
    linkedin_url: str | None
    phone: str | None = None


class Speaker(BaseModel):
    name: str
    internal: bool | None = Field(description="One of ours, one of theirs, or None when the name matches nobody we know.")
    prospect_id: uuid.UUID | None
    seconds: int
    share: float = Field(description="Their part of the talking, 0 to 1.")


class MeetingPrep(BaseModel):
    agent_brief: bool = Field(description="The Deal Assistant has written the deal's brief since this meeting was booked.")
    researched: bool = Field(description="The fallback prep has been written for this meeting.")
    brief_due: bool = Field(description="The deal cycle follows this meeting on an open deal, so a brief should come. False for a customer's meeting, a repeat of a series or one added by hand.")


class MeetingHidden(BaseModel):
    """Why a meeting isn't anyone's work: a customer's call, someone ignored it, nobody outside Beacon is on it, it has no account yet, or it's an event with several companies."""

    kind: Literal["customer", "ignored", "internal", "no_account", "many_companies"]
    until: UtcDatetime | None = Field(None, description="When its repeats come back. None with kind ignored means for good.")
    by: PersonRef | None = None
    at: UtcDatetime | None = None
    just_this_one: bool = False


class IgnoreMeetingIn(BaseModel):
    span: Literal["one", "days_30", "days_60", "forever"] = Field(description="one: only this meeting. The others cover all its repeats.")


class MeetingListItem(BaseModel):
    id: uuid.UUID
    title: str
    scheduled_at: UtcDatetime | None
    status: str = Field(description='"scheduled" until an outcome is logged; then an outcome value.')
    type: str | None
    call_level: str | None
    internal: bool
    account: MeetingAccount | None
    deal: MeetingDeal | None
    rep: PersonRef | None = Field(description="The deal's AE, else the account's, else whoever's calendar it's on.")
    sdr: PersonRef | None
    attendees_preview: list[MeetingAttendee] = Field(description="Up to four people from their side.")
    external_count: int
    top_seniority: Seniority | None = Field(description="The most senior person from their side.")
    prep: MeetingPrep
    needs_review: bool = Field(description="A client meeting with no account or no deal.")
    join_url: str | None
    source: str | None = Field(description="google_calendar, tldv, fireflies or manual.")
    score: int | None
    has_recording: bool
    hidden: MeetingHidden | None = Field(None, description="Set when it isn't work: lists leave these out unless asked.")
    held_from: Literal["recording", "stage_move", "email", "notes", "no_client"] | None = Field(
        None, description="Set when Beacon marked it itself: held from a recording someone from their side spoke on, notes showing them on the call, the deal moving on or a follow-up email; a no-show when only our people spoke (no_client). None when a rep logged it.")


class MeetingCounts(BaseModel):
    upcoming: int
    needs_outcome: int
    past: int


class MeetingList(BaseModel):
    needs_account_soon: int = Field(0, description="In the next 24 hours, with no account yet.")
    items: list[MeetingListItem]
    total: int
    counts: MeetingCounts
    next: MeetingListItem | None = Field(description="Your next meeting (or the one happening now).")
    review_soon: int = Field(description="Client meetings in the next 24 hours missing an account or deal.")
    plan_total: int | None = Field(None, description="For a Quota list: how many meetings the figure counts, before the viewer's privacy.")
    plan_private: int | None = Field(None, description="For a Quota list: how many of those the viewer may not see (calls they were not on that are not clearly an account's).")
    plan_points: int | None = Field(None, description="For a Quota list of an SDR's points (counted or pending): the points those meetings add up to.")


class PastMeeting(BaseModel):
    id: uuid.UUID
    title: str
    scheduled_at: UtcDatetime | None
    status: str
    type: str | None
    summary: str | None


class MeetingOutcome(BaseModel):
    notes: str | None
    summary: str | None
    minutes: str | None
    score: int | None
    went_right: str | None
    went_wrong: str | None
    next_steps: str | None


class MeetingLevel(BaseModel):
    source: str | None = Field(description='"manual" once an AE picks it; a re-sync never overrides that.')
    set_by: PersonRef | None
    set_at: UtcDatetime | None
    suggestion: LevelSuggestion


class NotetakerNote(BaseModel):
    """A notetaker's notes, from the email it sent someone after the call (gtm.modules.meetings.notetaker)."""

    id: uuid.UUID
    provider: str
    provider_label: str = Field(description='"Granola", "Gemini", "Otter"…')
    subject: str
    received_at: UtcDatetime
    text: str = Field(description="The notes as the notetaker wrote them, plain text.")
    doc_url: str | None = Field(description="The Google Doc the notes live in, when the email links one (Gemini).")
    mailbox: PersonRef | None = Field(description="Whose mailbox they came from.")


class MeetingDetail(MeetingListItem):
    attendees: list[MeetingAttendee]
    level: MeetingLevel
    brief: str | None
    story: str | None
    research: dict[str, Any] | None = Field(description="The last web-intel run, as the legacy research pipeline stored it.")
    recording: dict[str, Any] | None = Field(description="What tl;dv captured: transcript, notes, highlights, action items, risks, a follow-up draft.")
    recording_page: str | None = Field(description="The recording's page on tl;dv.")
    recording_id: uuid.UUID | None = Field(description="The tl;dv recording of this call: this meeting, or the recording paired with it.")
    twin_id: uuid.UUID | None = Field(description="The same call's other row: the calendar meeting a recording is of, or a calendar meeting's recording.")
    speakers: list[Speaker] = Field(description="Who talked and for how long, from the transcript.")
    notes: str | None = Field(description="tl;dv's own notes, markdown.")
    notetaker_notes: list[NotetakerNote] = Field(default_factory=list, description="Notes notetakers emailed the team after this call, newest first.")
    duration_minutes: int | None
    account_research: dict[str, Any] | None = Field(description="The account's older cached research: ICP analysis, intent, competitors, news.")
    outcome: MeetingOutcome
    client_check: str | None = Field(None, description="Why a meeting with a recording or notes isn't marked held: they don't show anyone from their side joining. For the rep to settle.")
    manually_linked: bool
    added_by: PersonRef | None
    added_at: UtcDatetime | None
    previous: list[PastMeeting] = Field(description="Earlier meetings with the same account (or deal), newest first.")


class AgentResearch(BaseModel):
    """What the agents found about a meeting's account: the read the Deal Assistant is sent."""

    research: dict[str, Any] = Field(description="The Sourcing Qualifier's read: verdict, tier, fit, intent, why, key signals. Empty until it has researched the account.")
    motion: str | None
    package: str | None
    personas: list[Any] = Field(description="Who to reach there, as the Sourcing Qualifier listed them.")
    signals: list[dict[str, Any]] = Field(description="The Intent agent's and the sweeps' signals from the last 90 days, newest first.")
    events: list[dict[str, Any]] = Field(description="Events they're confirmed at.")


class MeetingOptions(BaseModel):
    types: list[PicklistOption]
    outcomes: list[PicklistOption] = Field(description="Flags: held (it happened), closed (off the upcoming list).")
    call_levels: list[PicklistOption] = Field(description='Hint lines: who it\'s for, then "Run it as:" and "Next:".')
    zippy_documents: list[PicklistOption] = Field(description="Create with Zippy: {account}, {date}, {type}, {attendees} are filled in.")
