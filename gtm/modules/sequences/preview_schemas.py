"""What the sequence editor's preview takes and shows: how a sequence plays out for one person, and what the writer wrote for them when asked."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from gtm.platform.types import UtcDatetime


class PreviewIn(BaseModel):
    prospect_id: uuid.UUID | None = None
    start_at: datetime | None = None
    draft: bool = Field(True, description="Preview the draft being edited (when there is one) rather than the live version.")


class PreviewWritten(BaseModel):
    """What the writer wrote for this step and this person when the rep asked (outreach.draft_preview). An example: the real draft is written nearer its day."""

    status: Literal["writing", "written", "failed"]
    subject: str | None = None
    body: str | None = None
    note: str | None = Field(None, description="Why there's nothing: the writer's own reason, or that it didn't answer.")
    asked_at: UtcDatetime


class PreviewWriteIn(BaseModel):
    prospect_id: uuid.UUID
    numbers: list[int] | None = Field(None, max_length=50, description="The step numbers to write. Left out: every step the writer writes.")
    draft: bool = True


class PreviewItem(BaseModel):
    number: int
    kind: str
    drafted: bool = Field(False, description="The writer writes this step for each person, so there are no words of its own to show.")
    goal: str | None = Field(None, description="For a step the writer writes: what it's asked to do.")
    written: PreviewWritten | None = None
    summary: str
    at: UtcDatetime | None
    local: str | None = Field(description='When, in their time: "Tue 4 Nov, 10:12".')
    subject: str | None
    body: str | None
    skipped: str | None = Field(description="Why this step wouldn't happen for them.")
    missing: list[str]


class Preview(BaseModel):
    person: str
    timezone: str
    items: list[PreviewItem]
    real: bool = Field(False, description="A real prospect was picked, so the writer can be asked for them.")
    thin: list[str] = Field(default_factory=list, description="What the writer has little of for this person, shown in orange.")
    writes_left: int = Field(0, description="How many more previews this rep can have written this hour.")
    write_blocked: str | None = Field(None, description="Why the writer can't be asked right now.")
