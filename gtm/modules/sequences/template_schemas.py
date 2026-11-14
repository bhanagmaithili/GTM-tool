"""The shapes for "Write the template with AI" in the step editor."""
from __future__ import annotations

import uuid
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from gtm.platform.types import UtcDatetime

Channel = Literal["email", "linkedin_connect", "linkedin_message"]


class TemplateAsk(BaseModel):
    channel: Channel
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=10, max_length=1000)] = Field(description="What the rep wants the template to say, in their own words.")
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


class TemplateDraft(BaseModel):
    id: uuid.UUID
    channel: Channel
    status: Literal["writing", "written", "failed"]
    subject: str | None = None
    body: str | None = None
    note: str | None = Field(None, description="Why there's nothing usable: the writer's reason, what failed the check, or that it didn't answer.")
    asked_at: UtcDatetime
