from __future__ import annotations

import uuid
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field

from gtm.modules.research.schemas import ResearchRunRow
from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime


class PageContext(BaseModel):
    type: Literal["deal", "account", "prospect", "meeting", "call"]
    id: uuid.UUID
    label: str | None = Field(None, max_length=200)


class ThreadSummary(BaseModel):
    id: uuid.UUID
    title: str
    pinned: bool
    context: PageContext | None
    updated_at: UtcDatetime


class Card(BaseModel):
    id: str
    kind: str = Field(description="task, deal, note, email, prospect or meeting: which write Apply runs.")
    title: str
    lines: list[str]
    payload: dict[str, Any] = Field(description="The write to run on Apply, in the shape its existing endpoint takes.")
    status: Literal["pending", "applied", "dismissed", "failed"]
    result: dict[str, Any] | None = None


class RecordLink(BaseModel):
    type: str
    id: str
    label: str


class MessageView(BaseModel):
    id: uuid.UUID
    role: Literal["user", "zippy"]
    text: str
    steps: list[str] = []
    failed_steps: list[str] = Field(default_factory=list, description="Those of the steps that broke, tried twice.")
    cards: list[Card] = []
    records: dict[str, RecordLink] = Field(default_factory=dict, description="App path -> the record, for the links in text.")
    status: str
    cost_usd: float | None
    created_at: UtcDatetime


class ThreadDetail(ThreadSummary):
    messages: list[MessageView]


class ThreadCreate(BaseModel):
    context: PageContext | None = None


class ThreadUpdate(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=200)
    pinned: bool | None = None


class SendMessage(BaseModel):
    # Long enough to paste a batch of questions and answers to add to FAQs (about twenty).
    text: str | None = Field(None, max_length=24000)
    playbook: str | None = Field(None, description="A starter's key; its question is sent when text is empty.")
    context: PageContext | None = Field(None, description="The page the person is on now.")


class ActionDecision(BaseModel):
    status: Literal["applied", "dismissed", "failed"]
    error: str | None = Field(None, max_length=500)
    result: dict[str, Any] | None = Field(None, description="What applying produced, e.g. a document's links.")


class Starter(BaseModel):
    key: str
    label: str
    ask: str


class ZippyStatus(BaseModel):
    configured: bool = Field(description="False when the server has no Claude key: Zippy can't answer.")
    available: bool = Field(description="False while viewing as someone else, or over the monthly limit.")
    reason: str | None
    model: str
    spent_usd: float = Field(description="This person's Zippy spend this calendar month.")
    limit_usd: float | None
    starters: list[Starter]


class AiSettingsRead(BaseModel):
    monthly_limit_usd: float | None = Field(description="Per person per calendar month; empty means no limit.")
    workspace_limit_usd: float | None = Field(description="Everyone together per calendar month, set by the server (AI_WORKSPACE_LIMIT_USD); not editable here.")
    company_context: str = Field(description="What Zippy knows about Beacon; empty uses the built-in text.")
    default_context: str
    model: str
    effort: str
    prices: dict[str, float] = Field(description="The model's USD per million tokens: input, output, cache_read, cache_write.")
    updated_at: UtcDatetime | None
    updated_by: PersonRef | None


class AiSettingsWrite(BaseModel):
    monthly_limit_usd: float | None = Field(None, ge=0, le=10_000)
    company_context: str = Field("", max_length=8000)


class PersonUsage(BaseModel):
    user: PersonRef
    role: str | None
    answers: int = Field(description="Questions Zippy answered.")
    calls: int = Field(description="Requests to the model (an answer can take several).")
    input_tokens: int
    output_tokens: int
    cost_usd: float
    last_used: UtcDatetime | None


class CostLine(BaseModel):
    key: str
    label: str
    calls: int
    cost_usd: float


class DayCost(BaseModel):
    day: date
    calls: int
    cost_usd: float


class CallRow(BaseModel):
    at: UtcDatetime
    user: PersonRef | None
    feature: str
    model: str
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cost_usd: float
    outcome: str


class HealthDay(BaseModel):
    day: date
    answers: int
    failed: int = Field(description="Answers where a part broke or none could be finished.")


class HealthTool(BaseModel):
    tool: str
    failures: int


class ZippyHealth(BaseModel):
    days: list[HealthDay] = Field(description="Oldest first, days with no answers included.")
    tools: list[HealthTool] = Field(description="What broke over those days, most often first. Counts only, never what was asked.")


class UsageReport(BaseModel):
    days: int
    total_usd: float
    calls: int
    people: int
    month_usd: float = Field(description="Spend so far this calendar month.")
    by_person: list[PersonUsage]
    by_feature: list[CostLine]
    by_model: list[CostLine]
    by_day: list[DayCost]
    recent: list[CallRow]
    runs: list[ResearchRunRow] = Field(description="Research and prep runs in the window, newest first: who asked, for what, what it cost.")
