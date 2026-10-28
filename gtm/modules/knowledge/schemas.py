"""Team knowledge as the API shows it. Names start with Knowledge: schema names are global in the OpenAPI document."""
from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field

from gtm.platform.picklists import PicklistOption
from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime

Audience = Literal["everyone", "sdr", "ae", "leadership"]
Mode = Literal["always", "lookup"]


class KnowledgeSource(BaseModel):
    id: uuid.UUID
    title: str
    kind: str
    audience: list[Audience]
    mode: Mode = Field(description="always: in Zippy's standing brief and searched; lookup: only searched.")
    origin: Literal["google", "pdf", "text"]
    url: str | None
    file_name: str | None
    status: Literal["pending", "ready", "error"] = Field(description="pending: a Google file waiting to be fetched.")
    error: str | None
    words: int
    synced_at: UtcDatetime | None
    remote_modified_at: UtcDatetime | None = Field(description="When Google says the file last changed, as of the last check.")
    has_brief: bool
    brief_by: Literal["text", "claude", "person"] | None = Field(description="text: the source is short enough to be its own brief.")
    brief_stale: bool = Field(description="The source changed since its brief was written.")
    brief_chars: int
    added_by: PersonRef | None
    updated_at: UtcDatetime


class KnowledgeSourceDetail(KnowledgeSource):
    brief: str | None
    preview: str = Field(description="The start of the stored text.")
    text: str | None = Field(description="All of a pasted source's text, to edit; None for Google files and PDFs.")


class KnowledgeLibrary(BaseModel):
    items: list[KnowledgeSource]
    can_edit: bool = Field(description="Admins and people who manage the team add and change sources.")
    kinds: list[PicklistOption]
    brief_budget: int = Field(description="Characters of standing brief Zippy keeps in mind per person.")
    brief_used: dict[str, int] = Field(description="Characters of brief each audience gets now (sdr, ae, leadership, everyone).")
    direct_brief_limit: int = Field(description="A source this short (characters) is its own brief; longer ones need a summary.")


class KnowledgeSourceCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    kind: str = Field(min_length=1, max_length=40)
    audience: list[Audience] = Field(min_length=1)
    mode: Mode = "lookup"
    origin: Literal["google", "text"]
    url: str | None = Field(None, max_length=2000, description="A Google Docs, Sheets, Slides or Drive link (origin google).")
    text: str | None = Field(None, max_length=400_000, description="The document's text (origin text).")


class KnowledgePdfUpload(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    kind: str = Field(min_length=1, max_length=40)
    audience: list[Audience] = Field(min_length=1)
    mode: Mode = "lookup"
    file_name: str = Field(min_length=1, max_length=255)
    data: str = Field(max_length=21_000_000, description="The PDF, base64-encoded (up to 15 MB).")


class KnowledgeSourceUpdate(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=200)
    kind: str | None = Field(None, min_length=1, max_length=40)
    audience: list[Audience] | None = Field(None, min_length=1)
    mode: Mode | None = None
    text: str | None = Field(None, max_length=400_000, description="New text, for a pasted source.")


class KnowledgeBriefWrite(BaseModel):
    brief: str = Field(max_length=12_000, description="What Zippy keeps in mind from this source; empty clears it.")


class KnowledgeSummaryCost(BaseModel):
    model: str
    input_tokens: int
    output_tokens: int
    usd: float = Field(description="An estimate: the call is billed on what it actually uses.")


class KnowledgeHit(BaseModel):
    source_id: uuid.UUID
    title: str
    kind: str
    heading: str | None
    text: str
    url: str | None
    score: float
