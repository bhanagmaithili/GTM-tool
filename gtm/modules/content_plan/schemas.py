from __future__ import annotations

import ipaddress
import uuid
from datetime import date, datetime
from urllib.parse import urlsplit
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

MIN_IMPRESSIONS_OPTIONS = (50, 100, 250, 500)
SUGGESTION_OPTIONS = (3, 5, 8, 10)
MAX_KEYWORDS = 20
SetState = Literal["suggested", "approved", "rejected"]


class ResearchKeyword(BaseModel):
    keyword: str = Field(min_length=1, max_length=200)
    impressions: int = Field(0, ge=0, description="Search Console impressions over the last 12 weeks. There is no search volume, difficulty or intent: no tool for them is licensed.")
    clicks: int = Field(0, ge=0)
    source: Literal["search_console", "hand", "research"] = "search_console"
    intent: str | None = Field(None, description="The Research agent's intent word for the keyword (problem, solution, comparison...); only for source research.")
    priority: str | None = Field(None, description="The Research agent's priority (high, medium, low).")
    why: str | None = Field(None, description="Why the Research agent picked it, in its own words.")


class SlotResearchSource(BaseModel):
    title: str
    url: str
    why: str | None = None
    in_input: bool = False


class ResearchAuto(BaseModel):
    on: bool = Field(description="True: research runs by itself when a slot is made (the CEO's setting; ships OFF). A person can always press Run research now.")


class ResearchSetView(BaseModel):
    id: uuid.UUID
    state: SetState
    keywords: list[ResearchKeyword]
    min_impressions: int | None = None
    suggested_at: datetime | None = None
    approved_by_name: str | None = None
    approved_at: datetime | None = None


class WebSource(BaseModel):
    title: str = Field(max_length=200)
    url: str
    summary: str = Field("", max_length=400)
    kind: Literal["google", "competitor"]
    kept: bool = True


class ResearchItem(BaseModel):
    run_id: uuid.UUID
    channel: str | None
    sequence_name: str
    publish_on: date | None
    slot_state: str | None
    topic: str | None
    research: ResearchSetView | None = None
    web_sources: list[WebSource] = Field(default_factory=list, description="Pages found for Suggest new topics, each with its kept flag.")
    research_status: str = "none"
    research_themes: list[str] = Field(default_factory=list)
    questions: list[str] = Field(default_factory=list, description="The questions to answer chosen so far, kept on the slot's brief.")


class ResearchTopicIn(BaseModel):
    topic: str | None = Field(None, max_length=300, description="The topic picked or typed on Research. Left out: the topic stays as it is.")
    questions: list[str] | None = Field(None, max_length=20, description="The questions to answer, the whole list. Left out: they stay as they are.")


class ResearchList(BaseModel):
    items: list[ResearchItem]
    channels: list[str] = Field(description="The channels on the new flow that have a slot, for the Channel dropdown.")


class ResearchSuggestIn(BaseModel):
    min_impressions: int = Field(100, description="One of 50, 100, 250, 500.")
    suggestions: int = Field(5, description="One of 3, 5, 8, 10.")
    topic: str | None = Field(None, max_length=300, description="Narrow the queries to ones that share a word with this; the slot's topic when left out.")


class ResearchKeywordsIn(BaseModel):
    keywords: list[ResearchKeyword] = Field(min_length=1, max_length=20)


class ContentPlanPeople(BaseModel):
    researchers: list[uuid.UUID]
    planners: list[uuid.UUID]
    names: dict[uuid.UUID, str]


class ContentPlanPeopleIn(BaseModel):
    researchers: list[uuid.UUID] | None = None
    planners: list[uuid.UUID] | None = None


class ContentPlanAccess(BaseModel):
    admin: bool
    research: bool
    plan: bool


class ContentPlanMenu(BaseModel):
    new_menu: bool
    content: list[str]
    workflows: bool
    demand_gen: list[str] = Field(default_factory=list, description="Demand gen pages this person sees: overview, campaigns, lead_scoring, data_health, budget, and send for those who may send.")


# ---- Plan (M-2.9) ----
READERS = ("VP Professional Services", "Delivery director", "CFO", "Founder or CEO", "Revenue operations")
ANGLES = ("How-to", "Comparison", "Opinion", "Customer story", "Data and benchmark", "Product update")
CTAS = ("Book a demo", "Read the guide", "Subscribe", "None")
PROOF_POINTS = ("Approved customer numbers", "Case study", "Review-site rating", "Benchmark data")
KEYWORD_SOURCES = ("approved_set", "hand")
MAX_MOVE_DAYS = 5
SlotState = Literal["to_plan", "in_queue", "triggered"]


MAX_COMPETITOR_URLS = 5
LOCAL_HOST_ENDINGS = (".local", ".internal", ".localhost", ".lan")


def clean_urls(values: list[str]) -> list[str]:
    """Web addresses a person typed, one each: blanks and repeats dropped, only http(s) addresses with a public host (never localhost, a private or link-local IP, or an internal name: Studio fetches them), each at most 500 characters."""
    out: list[str] = []
    for raw in values:
        url = (raw or "").strip()
        if not url:
            continue
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        bad = parts.scheme not in ("http", "https") or not host or len(url) > 500 or host == "localhost" or host.endswith(LOCAL_HOST_ENDINGS) or "." not in host
        if not bad:
            try:
                ip = ipaddress.ip_address(host)
                bad = ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified
            except ValueError:
                pass
        if bad:
            raise ValueError(f"'{url[:60]}' is not a public web address (start with https://).")
        if url not in out:
            out.append(url)
    return out


class CaseStudyInputs(BaseModel):
    """What the team that ran the implementation (PCS) knows, for a case study slot: the writer reads it with the brief."""
    customer_context: str | None = Field(None, max_length=2000, description="Who the customer is and what they needed.")
    implementation_notes: str | None = Field(None, max_length=4000, description="What was implemented, how, and what happened on the way.")
    verified_metrics: list[str] = Field(default_factory=list, max_length=10, description="Results the team has checked, one per line (300 characters each). Sent as the team's own numbers, not as approved facts.")

    @field_validator("verified_metrics")
    @classmethod
    def _lines(cls, lines: list[str]) -> list[str]:
        kept = [" ".join(line.split()) for line in lines if line and line.strip()]
        if any(len(line) > 300 for line in kept):
            raise ValueError("Each metric is at most 300 characters.")
        return kept


class SlotBrief(BaseModel):
    topic: str | None = Field(None, max_length=300)
    keyword_source: Literal["approved_set", "hand"] | None = Field(None, description="The approved set for this slot (from Research), or keywords typed by hand.")
    hand_keywords: list[str] = Field(default_factory=list, max_length=MAX_KEYWORDS)
    reader: str | None = None
    angle: str | None = None
    cta: str | None = "Book a demo"
    competitor: str | None = Field(None, max_length=200, description="Comparison pages only: the rival the page is about. Read by the draft gate and the payload when the piece names none.")
    competitor_notes: str | None = Field(None, max_length=20000, description="Comparison pages only: public facts about the rival, one block per source (blank line between). Read as the research about them.")
    competitor_urls: list[str] = Field(default_factory=list, max_length=10, description="Comparison pages only: the rival's public web addresses (website, product pages, documentation, announcements), at most 5. The Research agent fetches the first 3.")
    proof_points: list[str] = Field(default_factory=list)
    proof_text: list[str] = Field(default_factory=list, max_length=10, description="Proof points as claim text, in the person's own words (one claim per line, 300 characters each): what a v2 drafter reads as brief.proof_points. The labels above stay for the older drafter.")
    notes: str | None = Field(None, max_length=4000)
    case_study: CaseStudyInputs | None = Field(None, description="Case study slots only: the PCS team's inputs.")
    questions: list[str] = Field(default_factory=list, max_length=20, description="Long-tail questions the piece should answer, picked by the author (found on Research with Find questions). The writer gets them with the brief.")

    @field_validator("questions")
    @classmethod
    def _questions(cls, lines: list[str]) -> list[str]:
        kept = list(dict.fromkeys(" ".join(line.split()) for line in lines if line and line.strip()))
        if any(len(line) > 300 for line in kept):
            raise ValueError("Each question is at most 300 characters.")
        return kept

    @field_validator("competitor_urls")
    @classmethod
    def _urls(cls, values: list[str]) -> list[str]:
        kept = clean_urls(values)
        if len(kept) > MAX_COMPETITOR_URLS:
            raise ValueError(f"At most {MAX_COMPETITOR_URLS} web addresses.")
        return kept

    @field_validator("proof_text")
    @classmethod
    def _claims(cls, lines: list[str]) -> list[str]:
        kept = [" ".join(line.split()) for line in lines if line and line.strip()]
        if any(len(line) > 300 for line in kept):
            raise ValueError("Each proof point is at most 300 characters.")
        return kept


class SlotOwner(BaseModel):
    id: uuid.UUID
    name: str


class SlotItem(BaseModel):
    needs_competitor: bool = Field(False, description="A comparison page slot: its brief asks for the rival and the research about them.")
    run_id: uuid.UUID
    channel: str | None
    sequence_name: str
    publish_on: date | None
    planned_on: date | None = Field(None, description="The date the channel schedule gave it; the owner may move it by up to 5 working days.")
    starts_on: date = Field(description="The day the slot triggers (its run's period start).")
    slot_state: SlotState
    brief: SlotBrief
    missing: list[str] = Field(description="What the brief still needs before the slot can go in the queue, in plain words.")
    research_state: Literal["none", "suggested", "approved", "rejected"] = "none"
    research_keywords: list[ResearchKeyword] = Field(default_factory=list)
    research_status: Literal["none", "running", "done", "failed"] = Field("none", description="The Studio Research agent's run for this slot.")
    research_themes: list[str] = Field(default_factory=list, description="Up to 5 suggested themes from the Research agent's questions and gaps: one click fills the brief topic.")
    research_sources: list[SlotResearchSource] = Field(default_factory=list)
    research_note: str | None = Field(None, description="Why the research did not finish, in plain words.")
    lane: Literal["to_plan", "in_queue", "running", "drafting", "packaging", "needs_attention", "done"] = Field("to_plan", description="Where the slot is, in words: To plan, In queue, Running (started, the draft is on its way), Needs attention (the reason is in note) or Done (its piece exists).")
    note: str | None = Field(None, description="The reason a started slot waits or needs attention, in plain words.")
    piece_id: uuid.UUID | None = Field(None, description="The piece the draft made, once it exists.")
    project: bool = Field(False, description="A project slot: people steps only, no draft and no piece.")
    step_text: str | None = Field(None, description="A project's progress in words: 'Step 2 of 5: Build', or 'Launched on <date>'.")
    step_person_id: uuid.UUID | None = Field(None, description="Who the project's current step is on.")
    step_kind: str | None = Field(None, description="The current step's kind (approve = Approval, publish = Launch).")
    piece_title: str | None = Field(None, description="Its title, read from the piece itself: a Done slot always shows the piece it claims.")
    piece_status: str | None = None
    owner: SlotOwner | None = Field(None, description="Who runs the slot's channel (the template's owner, else the channel's own owner); null when no person is named.")
    started_by: str | None = Field(None, description="Who made the slot's piece (a person, or 'the sequence <name>'); null until the piece exists.")
    piece_owner: str | None = Field(None, description="Who the piece is with now.")
    next_action: str | None = Field(None, description="The piece's next step in words.")
    web_sources: list[WebSource] = Field(default_factory=list, description="Pages found for Suggest new topics (top Google results and competitors), each with its kept flag; the Research agent gets the kept ones.")


class ProgressItem(BaseModel):
    piece_id: uuid.UUID
    title: str
    channel: str | None
    kind: str
    status: str
    stage: str = Field(description="Draft, Sent back, In review or Approved.")
    started_by: str | None = None
    owner: str | None = Field(None, description="Who the piece is with now.")
    next_action: str | None = None
    updated_at: datetime


class SlotList(BaseModel):
    to_plan: list[SlotItem]
    in_queue: list[SlotItem]
    started: list[SlotItem] = Field(default_factory=list, description="Slots that have started (Running, Needs attention, Done), newest first: a started slot never leaves Plan.")
    elsewhere: list[ProgressItem] = Field(default_factory=list, description="Open pieces no Plan slot made (made in Pieces, Studio or a channel's own page), so Plan shows everything in progress.")
    channels: list[str]
    addable: list[str] = Field(default_factory=list, description="The channels 'Add an unplanned piece' offers: on the new flow, set up and approved, Active, and not a Project. Does not depend on a slot existing.")
    notes: list[str] = Field(default_factory=list, description="Channels on the new flow that make no slots, and why (for example the channel is not set up and approved yet).")


class SlotOptions(BaseModel):
    readers: list[str]
    angles: list[str]
    ctas: list[str]
    proof_points: list[str]
    max_move_days: int = MAX_MOVE_DAYS


class SlotStepDone(BaseModel):
    launch_on: date | None = Field(None, description="Required when the current step is the Launch step.")


class SlotPublishIn(BaseModel):
    publish_on: date


class SlotAddIn(BaseModel):
    channel: str = Field(min_length=1, max_length=120, description="The channel's name as shown on the Plan page (a channel on the new flow that is set up and approved).")
    publish_on: date = Field(description="A working day, today or later, with no other slot of this channel on it.")
    topic: str | None = Field(None, max_length=300, description="Optional: saved as the slot's brief topic.")


class SlotRunNowResult(BaseModel):
    slot: SlotItem
    message: str = Field(description="One plain line: started, or why the draft did not begin.")


class CreateAheadResult(BaseModel):
    created: int
    channels: list[dict] = Field(description="Per channel on the new flow: how many slots were made, or why none were.")
