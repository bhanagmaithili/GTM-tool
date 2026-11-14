"""What the rebuilt reports return: their numbers, and the email those numbers become."""
from __future__ import annotations

import uuid
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from gtm.modules.reports.periods import PeriodType
from gtm.platform.types import UtcDatetime

Rag = Literal["green", "amber", "red"]
ReportKey = Literal["us", "india", "digest", "activity"]
PodKey = Literal["us", "india"]
Engine = Literal["classic", "new"]


class ReportPeriod(BaseModel):
    type: PeriodType
    start: date
    end: date
    label: str


class ReportLink(BaseModel):
    """A record the report names, and where it opens in the app."""

    id: uuid.UUID
    name: str
    url: str


class ReportEmail(BaseModel):
    subject: str
    html: str
    text: str


class PodRow(BaseModel):
    user_id: uuid.UUID | None = Field(description="None when the roster address has no active user.")
    name: str
    email: str
    calls: int
    connected: int
    voicemail: int
    no_answer: int
    unknown: int = Field(description="Calls with no disposition, outcome or duration to read.")
    connect_rate: float | None
    booked: int = Field(description="Prospects booked on a call, each counted once in the pod.")
    talk_minutes: float
    prospects: int = Field(description="Different prospects called.")
    target: float | None = Field(description="Connected calls the weekly target asks for over this period's weekdays.")
    rag: Rag | None
    average: float | None = Field(description="Calls a day over the five weekdays before the day (daily reports only).")
    flags: list[str]


class PodTotals(BaseModel):
    calls: int
    connected: int
    voicemail: int
    no_answer: int
    unknown: int
    connect_rate: float | None
    booked: int
    talk_minutes: float
    prospects: int
    target: float | None
    rag: Rag | None


class BookedProspect(BaseModel):
    rep: str
    prospect: ReportLink | None = Field(description="None for a booked call logged without a prospect.")
    title: str | None
    account: ReportLink | None
    deal: ReportLink | None
    booked_at: UtcDatetime
    meeting: ReportLink | None = Field(description="The first meeting set up after the call, never a cancelled or moved one.")
    meeting_at: UtcDatetime | None
    meeting_label: str
    mql: bool
    events: list[str]


class PodReport(BaseModel):
    pod: PodKey
    label: str
    period: ReportPeriod
    timezone: str = Field(description="How the pod's sales day is cut, in words.")
    rows: list[PodRow]
    totals: PodTotals
    booked: list[BookedProspect]


class PodPreview(BaseModel):
    report: PodReport
    email: ReportEmail


class ReportSwitch(BaseModel):
    key: ReportKey
    name: str
    engine: Engine = Field(description="Which version the scheduled email is: the classic one or the rebuilt one.")
    since: date | None = Field(description="When it was last switched.")
    notes_until: date | None = Field(description="The last day the rebuilt email carries its what-changed note.")


class PodMember(BaseModel):
    email: str
    user_id: uuid.UUID | None = Field(description="None when no active user has this address.")
    name: str
    on_call_report: bool = Field(description="False when the call report leaves them out of its rows (someone on the pod who doesn't call, "
                                             "such as an AE). They stay on the roster for the team activity report.")  # fmt: skip


class PodRoster(BaseModel):
    key: PodKey
    label: str
    members: list[PodMember]


class ReportSettingsView(BaseModel):
    reports: list[ReportSwitch]
    pods: list[PodRoster]
    can_manage: bool


class EngineChange(BaseModel):
    engine: Engine


class PodRosterChange(BaseModel):
    label: str = Field(min_length=1, max_length=60)
    emails: list[str] = Field(max_length=40, description="The reps' work addresses, in the order the report lists them.")
    call_report_skip: list[str] = Field(default_factory=list, max_length=40,
                                        description="Addresses on the roster the call report leaves out of its rows. Any not on the roster are ignored.")  # fmt: skip


class ActivityGoal(BaseModel):
    target: float = Field(description="The weekly target, for the period's weekdays.")
    rag: Rag | None


class ActivityRow(BaseModel):
    user_id: uuid.UUID
    name: str
    role: str
    calls: int
    connected: int
    connect_rate: float | None
    booked: int = Field(description="Prospects booked on a call, each counted once in the team.")
    emails_sent: int
    manual_emails: int
    instantly_emails: int
    replies: int
    linkedin: int
    whatsapp: int
    imessage: int = 0
    video_pitch: int = 0
    connected_goal: ActivityGoal | None
    emails_goal: ActivityGoal | None
    booked_goal: ActivityGoal | None
    flags: list[str]


class ActivityTotals(BaseModel):
    calls: int
    connected: int
    connect_rate: float | None
    booked: int
    emails_sent: int
    manual_emails: int
    instantly_emails: int
    replies: int
    linkedin: int
    whatsapp: int
    imessage: int = 0
    video_pitch: int = 0
    unattributed_emails: int = Field(description="Sends from our domains no user is mapped to; not in any row.")


class ActivityReport(BaseModel):
    period: ReportPeriod
    timezone: str
    rows: list[ActivityRow]
    totals: ActivityTotals


class ActivityPreview(BaseModel):
    report: ActivityReport
    email: ReportEmail


class DigestMove(BaseModel):
    deal: ReportLink
    account: ReportLink | None
    from_stage: str
    to_stage: str
    outcome: Literal["won", "lost", "parked", "forward", "back"] = Field(description="Parked: out of the active pipeline without being lost.")
    by: str = Field(description="Who made the last move, or how it was made.")
    at: UtcDatetime
    amount: float | None


class DigestAccount(BaseModel):
    account: ReportLink
    status: str
    by: str
    at: UtcDatetime
    reason: str | None


class DigestProspect(BaseModel):
    prospect: ReportLink
    account: ReportLink | None
    by: str
    at: UtcDatetime


class DigestImport(BaseModel):
    name: str
    kind: Literal["accounts", "prospects", "marketing", "prospecting"]
    accounts: int
    by: str
    at: UtcDatetime


class DigestReport(BaseModel):
    period: ReportPeriod
    timezone: str
    moves: list[DigestMove] = Field(description="Deals whose stage moved, net over the period: first stage to last, unchanged ones left out.")
    accounts: list[DigestAccount]
    prospects: list[DigestProspect]
    imports: list[DigestImport]


class DigestPreview(BaseModel):
    report: DigestReport
    email: ReportEmail
