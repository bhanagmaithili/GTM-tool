"""Organic and AEO API shapes (Phase 2 pilot, contract section 5). One Pydantic model per payload; the pages (hand E) are typed against these. Nothing here stores anything: gaps are findings of the AI answers audit, site findings are findings of the site audit."""
from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

BannerKind = Literal["info", "warn", "bad"]
RunStatus = Literal["done", "partial", "needs_input", "failed", "running"]


class BannerOut(BaseModel):
    kind: BannerKind
    text: str = Field(description="The exact words of the refusal / empty state (mock screen 6). Shown as is.")


class RunOut(BaseModel):
    id: uuid.UUID
    at: datetime
    what: str | None = Field(None, description="What was checked (the audit's name); the site audit's Runs table shows it.")
    status: RunStatus
    message: str = Field(description="The result in plain words.")
    what_to_do: str = Field(description="What the person does next; 'Nothing.' when nothing.")


class Citations(BaseModel):
    chatgpt: int | None = None
    claude: int | None = None
    google_aio: int | None = None


class TrendPoint(BaseModel):
    week: date
    chatgpt: int | None = None
    claude: int | None = None
    google_aio: int | None = None


class GapOut(BaseModel):
    id: uuid.UUID = Field(description="The finding id (a gap is a finding of the AI answers audit; fingerprint = prompt + engine).")
    prompt: str
    engine: str
    cited_instead: list[str] = Field(default_factory=list)
    seen_weeks: int = 1
    status: Literal["open", "in_plan", "ignored"]
    slot_id: uuid.UUID | None = None
    slot_date: date | None = None
    ignored_by: str | None = Field(None, description="Who ignored it (the mock shows 'Ignored by Vinay').")
    slot_url: str | None = Field(None, description="Relative path to open the slot in Plan (a real route: /marketing/content/plan?slot=<slot id>); None when there is no slot.")


class PublishedOut(BaseModel):
    piece_id: uuid.UUID
    title: str
    question: str | None = Field(None, description="The question this page answers: the title of the gap (finding) it was made for; None for a page not made from a gap.")
    published_on: date | None = Field(None, description="The day it was published, in IST.")
    gap_id: uuid.UUID | None = None
    cited_since: date | None = Field(None, description="First week the page was cited; None = 'Not tracked yet' or 'Not cited yet'.")
    tracked: bool = Field(True, description="False when the live address of the page is missing (so citations cannot be matched).")


class AiAnswersOut(BaseModel):
    channel_id: uuid.UUID | None = None
    week_of: date | None = None
    last_read_at: datetime | None = None
    next_read: date | None = Field(None, description="The next Monday read; None when the monitor is off.")
    prompts_tracked: int | None = None
    citations: Citations = Field(default_factory=Citations)
    mention_rate: float | None = Field(None, description="Percent, all engines (39.3 means 39.3%).")
    trend: list[TrendPoint] = Field(default_factory=list)
    gaps: list[GapOut] = Field(default_factory=list)
    published: list[PublishedOut] = Field(default_factory=list)
    runs: list[RunOut] = Field(default_factory=list)
    banner: BannerOut | None = None


class StatsOut(BaseModel):
    open: int = 0
    high: int = 0
    medium: int = 0
    low: int = 0
    pages_checked: int | None = None
    fixed_since: int = 0


class FindingOut(BaseModel):
    id: uuid.UUID
    severity: Literal["high", "medium", "low"]
    page: str | None = Field(None, description="The page address (path) the finding is about.")
    detail: str
    first_seen: date
    status: Literal["open", "fixed", "dismissed"]
    flag: Literal["please_check"] | None = None
    task_id: uuid.UUID | None = None
    task_due: date | None = None
    hidden_below_threshold: bool = Field(False, description="True when the finding is below 'Show findings at least' (kept, no task).")
    fixed_on: date | None = Field(None, description="The day a later audit stopped showing it (for 'Fixed on 1 Dec: please check').")
    piece_id: uuid.UUID | None = Field(None, description="The Website fix piece made from this finding by Add to Plan (a draft piece, not a Plan slot), while it is open.")
    piece_url: str | None = Field(None, description="Relative path to open that piece (/marketing/pieces/<id>); the row shows 'Open Website fix' instead of Add to Plan.")
    task_url: str | None = Field(None, description="Relative path to open the task (a real route: /marketing/my-day?tab=my_day&task=<task id>); None when there is no task.")
    note: str | None = Field(None, description="A plain line the person reads on this row, e.g. 'Still there on 1 Dec, although the task was closed on 28 Nov. The task was reopened for Vinay.'")


class SearchConsoleOut(BaseModel):
    property: str | None = None
    last_read: date | None = Field(None, description="When the CRM last read Search Console (the sync's own time).")
    last_week: date | None = Field(None, description="The date of the latest weekly number stored (e.g. 15 Nov for '12 weeks stored, to 15 Nov'); None when none is stored.")
    weeks_stored: int = 0
    unmatched_pages: int | None = Field(None, description="Pages Search Console could not match to the site map; None until a source stores it (the screen hides the line).")


class SiteAuditOut(BaseModel):
    channel_id: uuid.UUID | None = None
    next_run: datetime | None = None
    threshold: Literal["low", "medium", "high"] = Field("medium", description="The channel's 'Show findings at least'; it words the '<N> low findings are hidden by ...' line.")
    stats: StatsOut = Field(default_factory=StatsOut)
    findings: list[FindingOut] = Field(default_factory=list)
    hidden_count: int = 0
    runs: list[RunOut] = Field(default_factory=list)
    search_console: SearchConsoleOut = Field(default_factory=SearchConsoleOut)
    banner: BannerOut | None = None


class RunAccepted(BaseModel):
    run_id: uuid.UUID


class SlotAdded(BaseModel):
    slot_id: uuid.UUID
    slot_date: date


class PieceMade(BaseModel):
    piece_id: uuid.UUID = Field(description="The Website fix piece made from the finding (asking twice returns the same piece).")
    piece_url: str = Field(description="Relative path to open it: /marketing/pieces/<id>.")
    already: bool = Field(False, description="True when the finding already had its Website fix (asking again).")
    message: str = Field(description="What the person is told: shown as a notice on the page.")
