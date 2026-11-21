"""What the sourcing-to-won views answer with."""
from __future__ import annotations
import uuid
from datetime import date
from typing import Literal
from pydantic import BaseModel, Field

from gtm.modules.analytics.meeting_schemas import OutreachMeetingCounts
from gtm.modules.analytics.schemas import Rate
from gtm.modules.analytics.team_schemas import TeamLine


class JourneyStep(BaseModel):
    key: str
    label: str
    group: str
    count: int = Field(description="Accounts, once each, that passed this step in the period.")
    trust: Literal["solid", "partial", "new"]
    trust_note: str = Field(description="How far the number can be leaned on, and why.")
    now: str | None = Field(default=None, description="What's sitting at this step right now, in a phrase.")
    to: str | None = None


class Attention(BaseModel):
    key: str
    tone: Literal["bad", "warn", "default"]
    text: str
    who: str
    to: str


class RepFunnel(BaseModel):
    id: uuid.UUID
    name: str
    role: str
    reached: int
    responded: int
    meeting: int
    demo_done: int
    qualified: int
    won: int


class PeopleReached(BaseModel):
    reached: int
    responded: int
    positive: int
    negative: int


class FunnelAnswer(BaseModel):
    steps: list[JourneyStep]
    people: PeopleReached
    attention: list[Attention]
    by_rep: list[RepFunnel]


class SourcingTiles(BaseModel):
    waiting: int
    agency: int
    approved: int
    set_aside: int
    researched: int
    set_aside_unresearched: int
    test_left_out: int


class MotionRow(BaseModel):
    motion: str
    label: str
    researched: int
    target: int
    needs: int
    non: int
    none: int
    waiting: int
    agency: int
    approved: int


class SourceRow(BaseModel):
    source: str
    n: int
    targets: int
    fallback: int


class AgentRun(BaseModel):
    slot: str
    label: str
    ok: int
    failed: int
    no_result: int
    exa: int
    moltsets: int


class OlderWaiting(BaseModel):
    waiting: int
    done: int
    planned: int
    skipped: int


class Uploads(BaseModel):
    n: int
    rows: int
    created: int
    first: date | None
    last: date | None


class SourcingAnswer(BaseModel):
    tiles: SourcingTiles
    motions: list[MotionRow]
    sources: list[SourceRow]
    runs: list[AgentRun]
    older: OlderWaiting
    batches: Uploads


class AccountRow(BaseModel):
    id: uuid.UUID
    name: str
    role: str
    n: int
    parked: int
    no_people: int
    never: int
    quiet_30: int
    open_deal: int
    w_alerts: int


class NamedCount(BaseModel):
    key: str
    n: int
    other: int = 0


class AccountsAnswer(BaseModel):
    aes: list[AccountRow]
    sdrs: list[AccountRow]
    total: int
    no_owner: int
    no_owner_parked: int
    sdr_live: int
    sdr_quiet: int
    status: list[NamedCount]
    watch: list[NamedCount]
    alerts: list[NamedCount]


class PeopleRow(BaseModel):
    id: uuid.UUID
    name: str
    role: str
    n: int
    mailable: int
    verified: int
    phone: int
    li: int
    waiting: int
    w_role: int
    touched: int
    pos: int
    neg: int


class PeopleTotals(BaseModel):
    n: int
    w_email: int
    verified: int
    unknown: int
    bounced: int
    phone: int
    li: int
    title: int
    w_role: int
    dnc: int
    cooldown: int
    waiting: int
    ready: int
    by_agent: int


class AgentProgress(BaseModel):
    done: int
    planned: int
    older: int
    skipped: int
    runs_ok: int
    runs_no_result: int
    moltsets: int
    exa: int


class ProspectingAnswer(BaseModel):
    total: PeopleTotals
    outcome: list[NamedCount]
    sdrs: list[PeopleRow]
    aes: list[PeopleRow]
    agent: AgentProgress


class RepActivity(BaseModel):
    id: uuid.UUID
    name: str
    role: str
    outreach: OutreachMeetingCounts = Field(default_factory=OutreachMeetingCounts, description="First meetings from outreach: booked in the period, and with a date in it (S-1.9).")
    accounts_touched: int = Field(0, description="Different accounts with any outbound touch by them in the period: an email sent, a call dial, a LinkedIn connect or message. Not People reached (who they reached, any touch).")
    reached: int
    responded: int
    email_replies: int = 0
    positive: int
    negative: int
    other: int = Field(0, description="Of the people who answered, those whose latest outcome is neither positive nor negative, counted directly (not responded minus the two).")
    calls: int
    connected: int
    emails: int
    linkedin: int
    linkedin_connects: int = Field(0, description="LinkedIn connection requests sent (Watchtower-confirmed or marked sent by the rep). Part of linkedin.")
    linkedin_messages: int = Field(0, description="LinkedIn messages sent after a connection, same sources. Part of linkedin.")
    accepted: int = Field(0, description="Connection requests the person accepted, by the rep's Watchtower link with them: part of linkedin_connects.")
    linkedin_replies: int = Field(0, description="Different people who wrote back on LinkedIn (a reply the Watchtower monitor matched to them).")
    linkedin_positive: int = Field(0, description="Of the people who wrote back on LinkedIn, those whose latest outcome is positive.")
    linkedin_negative: int = Field(0, description="Of the people who wrote back on LinkedIn, those whose latest outcome is a no or an opt-out.")
    responded_calls: int = Field(0, description="Different people whose call connected: the calls part of responded. A person who answered two ways is in each part, once in responded.")
    call_positive: int = Field(0, description="Of the people whose call connected, those whose latest connected call's own outcome is positive (demo booked, interested, meeting confirmed).")
    call_negative: int = Field(0, description="Of the people whose call connected, those whose latest connected call's own outcome is negative (not interested, poor fit, do not contact). The rest of responded_calls is other.")
    email_bounced: int = Field(0, description="Campaign emails of theirs that bounced in the period.")
    email_positive: int = Field(0, description="Of the people who emailed back, those whose latest outcome is positive.")
    email_negative: int = Field(0, description="Of the people who emailed back, those whose latest outcome is a no or an opt-out.")
    voicemails: int = Field(0, description="Calls logged with the outcome Left a voicemail. They are also in calls.")
    whatsapp: int = Field(0, description="WhatsApp touches the rep logged or marked sent. By hand, not checked, no target.")
    imessage: int = Field(0, description="iMessage steps the rep marked sent. By hand, not checked, no target.")
    video_pitch: int = Field(0, description="Video pitch steps the rep marked sent. By hand, not checked, no target.")
    meetings: int
    new_meetings: int
    booked: int
    demos: int
    qualified: int
    overdue: int
    drafts: int


class NoRep(BaseModel):
    emails: int
    calls: int
    linkedin: int
    meetings: int = 0  # on a deal and an account nobody owns: they count for nobody's row (Unassigned)
    # Touches nobody's number holds (the account has no owner, the person has no account, or no rep is on it): listed by ``/analytics/activity/unassigned-rows``.
    unassigned_calls: int = 0
    unassigned_emails: int = 0
    unassigned_linkedin: int = 0


class WeeklyTargets(BaseModel):
    emails_sent: float | None = None
    calls_connected: float | None = None
    demos_booked: float | None = None
    demos_done: float | None = None


class DraftsWaiting(BaseModel):
    id: uuid.UUID
    name: str
    waiting: int


class Campaigns(BaseModel):
    """What waits on people, as the small strip on Activity (the campaigns table is on the Campaigns tab)."""

    by_rep: list[DraftsWaiting]
    inboxes: int
    manual_linkedin: int


class ActivityAnswer(BaseModel):
    sdrs: list[RepActivity]
    aes: list[RepActivity]
    others: list[RepActivity]
    no_rep: NoRep
    sdr_targets: WeeklyTargets
    ae_targets: WeeklyTargets
    campaign: Campaigns
    team: TeamLine | None = None  # None while a geography is chosen: the lists behind the line are the whole team's


class MoneyGroup(BaseModel):
    deals: int
    value: float
    no_value: int


class StageRow(BaseModel):
    id: str
    label: str
    deals: int
    value: float
    no_value: int
    med_days: int | None = None
    on_track: int
    slowing: int
    stalled: int


class AeDeals(BaseModel):
    id: uuid.UUID | None
    name: str
    open: int
    qualified: int
    qualified_value: float
    demo: int
    early: int
    stalled: int
    no_value: int


class TopDeal(BaseModel):
    id: uuid.UUID
    name: str
    stage: str
    value: float | None
    close_date: date | None
    ae: str | None
    momentum: str | None


class DealOutcome(BaseModel):
    won: int
    won_value: float
    lost: int
    win_rate: Rate


class DealsAnswer(BaseModel):
    qualified: MoneyGroup
    demo: MoneyGroup
    early: MoneyGroup
    outcome: DealOutcome
    on_track: int
    slowing: int
    stalled: int
    stages: list[StageRow]
    by_ae: list[AeDeals]
    top: list[TopDeal]
    deals_total: int
    import_day: int
    with_acv: int
    meetings_unmarked: int
    first_meetings_marked: int


class MyAttainment(BaseModel):
    quota: float
    closed: float
    attainment: float | None
    pipeline: float
    pipeline_goal: float
    coverage: float | None


class Waiting(BaseModel):
    key: str
    text: str
    count: int
    to: str


class MineAnswer(BaseModel):
    role: str
    steps: list[JourneyStep]
    activity: RepActivity
    accounts: int
    accounts_parked: int
    accounts_with_deal: int
    people: int
    people_mailable: int
    people_verified: int
    people_phone: int
    waiting: list[Waiting]
    deals: list[StageRow]
    attainment: MyAttainment | None
    targets: WeeklyTargets
