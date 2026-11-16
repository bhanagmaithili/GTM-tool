"""What the sequence editor's preview takes and shows: how a sequence plays out for one person, and what the writer wrote for them when asked."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from gtm.modules.outreach.preview_test import TestFrom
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
    earlier: bool = Field(False, description="Written before this step was last saved, so the step may have changed since.")


class PreviewRecent(BaseModel):
    """Someone this rep had previews written for in this sequence lately, to come back to."""

    prospect_id: uuid.UUID
    name: str
    asked_at: UtcDatetime


class PreviewWriteIn(BaseModel):
    prospect_id: uuid.UUID
    numbers: list[int] | None = Field(None, max_length=50, description="The step numbers to write. Left out: every step the writer writes.")
    draft: bool = True


class PreviewItem(BaseModel):
    number: int
    kind: str
    drafted: bool = Field(False, description="The writer writes this step for each person, so there are no words of its own to show.")
    ai_pieces: int = Field(0, description="How many {{ai: ...}} pieces the step's own words have: each is written for the person, and Write it fills them for this one.")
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
    signed_as: str = Field("The Beacon team", description="Who the words are signed by in this preview: the prospect's assigned SDR or AE, else The Beacon team. Never the person previewing.")
    real: bool = Field(False, description="A real prospect was picked, so the writer can be asked for them.")
    thin: list[str] = Field(default_factory=list, description="What the writer has little of for this person, shown in orange.")
    writes_left: int = Field(0, description="How many more previews this rep can have written this hour.")
    write_blocked: str | None = Field(None, description="Why the writer can't be asked right now.")
    recent: list[PreviewRecent] = Field(default_factory=list, description="The people this rep had previews written for here in the last 14 days, newest first.")
    test_from: list[TestFrom] = Field(default_factory=list, description="Where a test email of a step can go from: the rep's own mailbox, then their outreach inboxes that can send.")


class PreviewTestIn(BaseModel):
    """Send test email: the step as written for this prospect, to the rep's own address. There is no recipient to give."""

    prospect_id: uuid.UUID
    number: int = Field(ge=1, le=200, description="The step's number.")
    from_inbox_id: uuid.UUID | None = Field(None, description="One of the rep's outreach inboxes or aliases. Empty: their own mailbox.")
    draft: bool = True
