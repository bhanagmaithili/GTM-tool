"""Starting a campaign from an account's assignment task, and what's done with a finished one."""
from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, Field


class StartCampaign(BaseModel):
    contact_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)
    sequence_id: uuid.UUID | None = None


class StartResult(BaseModel):
    enrolled: int
    queued: int
    skipped: list[str]


class FinishedChoice(BaseModel):
    choice: Literal["nurture", "close"]
