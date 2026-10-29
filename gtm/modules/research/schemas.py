"""Research as the API sends it: claims carry the numbers of the sources they rest on, listed once per brief."""
from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from gtm.modules.accounts.research import AccountResearch
from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime


class SourceRef(BaseModel):
    type: Literal["prospect", "account", "deal", "meeting", "knowledge"]
    id: uuid.UUID


class ResearchSource(BaseModel):
    n: int = Field(description="The number claims cite it by.")
    kind: Literal["web", "crm", "knowledge"] = Field(description="A web page, one of our CRM records, or Beacon's knowledge library.")
    title: str
    url: str | None
    domain: str | None
    published: str | None = Field(description="When the page was published, as the search reported it.")
    ref: SourceRef | None = Field(description="The CRM record or library document it links to in the app.")


class CitedClaim(BaseModel):
    text: str
    cites: list[int] = Field(description="The numbers of the sources it rests on; empty for the research's own reasoning.")


class CitedSignal(BaseModel):
    direction: Literal["for", "against"]
    kind: str
    title: str
    detail: str
    when: str
    cites: list[int]


class CitedContact(BaseModel):
    role: str
    why: str
    prospect: int | None = Field(description="The source number of the prospect we have in that role.")


class CitedApproach(BaseModel):
    opener: str
    channels: str
    next_steps: list[str]
    who_first: list[CitedContact]


class CitedVerdict(BaseModel):
    fit: Literal["strong", "possible", "weak", "not_a_fit"]
    score: int = Field(description="ICP fit, 0-10.")
    confidence: Literal["high", "medium", "low"]
    why: list[CitedClaim]
    risks: list[CitedClaim]


class AccountResearchBrief(BaseModel):
    thesis: list[CitedClaim]
    about: list[CitedClaim]
    why_now: list[CitedClaim]
    signals: list[CitedSignal]
    beacon_angle: list[CitedClaim]
    implementation: list[CitedClaim]
    competitors: list[CitedClaim]
    approach: CitedApproach
    outbound_summary: list[CitedClaim]
    rep_feedback: list[CitedClaim]
    verdict: CitedVerdict
    fields_written: list[str] = Field(description="The account fields this research filled in (the others were typed by people and kept).")


class ResearchRun(BaseModel):
    id: uuid.UUID
    status: Literal["running", "ready", "failed"]
    started_at: UtcDatetime
    finished_at: UtcDatetime | None
    error: str | None
    requested_by: PersonRef | None
    searches: int
    cost_usd: Decimal


class AccountResearchView(BaseModel):
    """The latest research run, the latest brief it finished, and its sources."""

    run: ResearchRun | None = Field(description="The latest run: running, failed or the one the brief came from.")
    brief: AccountResearchBrief | None
    researched_at: UtcDatetime | None
    sources: list[ResearchSource]
    legacy: AccountResearch | None = Field(description="The earlier research without sources, until this account is researched again.")


class CallQuestion(BaseModel):
    ask: str
    kind: Literal["poke", "qualify", "discovery"]


class CallObjection(BaseModel):
    they_say: str
    respond: str
    then_ask: str
    cites: list[int]


class BattleCard(BaseModel):
    against: str
    evidence: str
    quick_dismiss: str
    landmines: list[str]
    proof: str
    cites: list[int]


class Commitment(BaseModel):
    who: Literal["us", "them"]
    what: str
    status: Literal["done", "open", "overdue"]
    cites: list[int]


class CallLastTime(BaseModel):
    when: str
    their_words: list[CitedClaim]
    commitments: list[Commitment]
    open_loops: list[str]
    changed: list[CitedClaim]


class TalkingPoint(BaseModel):
    point: str
    why_them: str
    proof: str
    cites: list[int]


class CallPrepBrief(BaseModel):
    call_type: Literal["first", "follow_up"]
    call_number: int = Field(description="Which call this is with them: 1 for the first dial.")
    conversations: int = Field(description="Calls they picked up, replies and meetings so far.")
    glance: list[CitedClaim]
    goal: str
    opener: str
    problem: str
    questions: list[CallQuestion]
    objections: list[CallObjection]
    ask: str
    guardrails: list[CitedClaim]
    last_time: CallLastTime | None
    talking_points: list[TalkingPoint]
    battle_cards: list[BattleCard]
    voicemail: str


class PrepNotes(BaseModel):
    """A rep's own prep notes, pasted in from wherever they gathered them. Nothing checks or sources them."""

    text: str
    by: PersonRef | None
    at: UtcDatetime


class PrepNotesIn(BaseModel):
    text: str = Field(min_length=1, max_length=20_000, description="The notes as pasted; plain text or markdown.")


class PrepContext(BaseModel):
    text: str = Field(description="What our CRM knows, written as a prompt to take to your own AI. Copying it costs nothing.")


class CallPrepView(BaseModel):
    """The latest prep for calling this person, and whether it still holds (no new touch since, under two weeks old)."""

    run: ResearchRun | None
    brief: CallPrepBrief | None
    prepared_at: UtcDatetime | None
    fresh: bool = Field(description="False once there's a new touch with them or it's two weeks old: prepare again before the call.")
    sources: list[ResearchSource]
    notes: PrepNotes | None = Field(description="The rep's own notes, pasted in instead of (or beside) our prep.")


class PrepAttendee(BaseModel):
    name: str
    role: str
    background: list[CitedClaim]
    told_us: list[CitedClaim]
    focus: str
    prospect: int | None = Field(description="The source number of their prospect record.")


class PrepHypothesis(BaseModel):
    evidence: list[CitedClaim]
    pain: str = Field(description="A hypothesis to test, not a fact.")
    test: str


class PrepAgendaItem(BaseModel):
    minutes: int
    item: str


class PrepQuestion(BaseModel):
    question: str
    meddpicc: str


class PrepGap(BaseModel):
    dimension: str
    known: str
    ask: str
    cites: list[int]


class PrepDemoStop(BaseModel):
    show: str
    pain: str
    question: str


class PrepProof(BaseModel):
    customer: str
    result: str
    cites: list[int]


class MeetingPrepBrief(BaseModel):
    why_they_came: list[CitedClaim]
    goal: str
    learn: str
    risk: str
    attendees: list[PrepAttendee]
    missing_roles: list[str]
    situation: list[CitedClaim]
    hypotheses: list[PrepHypothesis]
    agenda: list[PrepAgendaItem]
    agenda_to_send: str
    discovery: list[PrepQuestion]
    gaps: list[PrepGap]
    talk_track: str
    demo: list[PrepDemoStop]
    objections: list[CallObjection]
    competition: list[BattleCard]
    proof: list[PrepProof]
    success: list[str]


class MeetingPrepView(BaseModel):
    run: ResearchRun | None
    brief: MeetingPrepBrief | None
    prepared_at: UtcDatetime | None
    sources: list[ResearchSource]
    notes: PrepNotes | None = Field(description="The rep's own notes, pasted in instead of (or beside) our prep.")


class ResearchRunRow(BaseModel):
    """One research or prep run, for the AI usage audit."""

    at: UtcDatetime
    kind: Literal["account", "prospect", "call", "meeting"]
    label: str
    subject: str = Field(description="The account, person or meeting it was for.")
    subject_type: Literal["account", "prospect", "meeting"]
    subject_id: uuid.UUID | None
    user: PersonRef | None = Field(description="Who asked for it.")
    status: Literal["running", "ready", "failed"]
    searches: int
    cost_usd: float
