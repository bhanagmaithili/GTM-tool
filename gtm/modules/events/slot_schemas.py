"""The event agent buttons' read models: which agents are set up, and what the checklist agent suggested."""
from __future__ import annotations

import uuid
from datetime import date

from pydantic import BaseModel, Field


class SlotStatus(BaseModel):
    slot: str
    ready: bool = Field(description="The slot is on and has an agent ID, so its button can run.")
    reason: str | None = Field(default=None, description="Why the button is disabled, when it is.")


class ChecklistSuggestion(BaseModel):
    key: str
    stage: str
    title: str
    owner_function: str | None = None
    due_date: date | None = None
    required: bool = False


class ChecklistSuggestions(BaseModel):
    status: str = Field(description="The last tailoring run: none, queued, running, succeeded or failed.")
    items: list[ChecklistSuggestion] = []
    error: str | None = None


class ChecklistTailorStarted(BaseModel):
    run_id: uuid.UUID
