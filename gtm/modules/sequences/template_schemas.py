"""The shapes for "Write the template with AI" in the step editor."""
from __future__ import annotations

import uuid
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from gtm.platform.types import UtcDatetime

Channel = Literal["email", "linkedin_connect", "linkedin_message"]


class TemplateAsk(BaseModel):
    channel: Channel
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=2000)] = Field(description="What the rep wants the template to say, in their own words, with anything they added after the writer asked for more.")
    step_number: int = Field(1, ge=1, le=50, description="Where the step sits in the sequence, so a first touch and a follow-up read differently.")
    in_thread: bool = Field(False, description="An email sent as a reply in the earlier thread: it has no subject of its own.")


class TemplateVariable(BaseModel):
    key: str
    label: str
    fills: str = Field(description="What it becomes for each person.")


class TemplateWriterState(BaseModel):
    ready: bool = Field(description="The template writer is switched on and has its agent.")
    why_not: str | None = None
    variables: list[TemplateVariable] = Field(description="The variables a template can use, for the editor's View variables pop-up.")
    when_blank: str
    pieces_ready: bool = Field(False, description="The piece writer is switched on for this workspace: {{ai: ...}} pieces in a step's own words are written for each person.")
    max_pieces: int = 3
    piece_syntax: str = "{{ai: instruction}}"
    piece_help: str = ""


class TemplateDraft(BaseModel):
    id: uuid.UUID
    channel: Channel
    status: Literal["writing", "written", "failed", "declined"] = Field(description="declined: the writer answered that it needs more from the rep; note says what.")
    subject: str | None = None
    body: str | None = None
    note: str | None = Field(None, description="Declined: what the writer needs. Failed: what failed the check, or that it didn't answer. Written: anything it left out and why.")
    asked_at: UtcDatetime
