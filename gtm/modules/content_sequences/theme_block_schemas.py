"""The shapes of the Choose-the-theme block (theme_block.py)."""
from __future__ import annotations

import uuid
from datetime import date

from pydantic import BaseModel, Field


class ThemeIdea(BaseModel):
    id: uuid.UUID
    title: str
    why: str | None = Field(None, description="Why now, from the backlog idea.")
    rank: int = Field(description="1 is the next idea the channel would use.")


class ThemeTaskView(BaseModel):
    applies: bool = Field(description="False when the task is not a sequence run's theme task: the drawer then shows nothing extra.")
    task_open: bool = False
    run_id: uuid.UUID | None = None
    sequence_name: str | None = None
    channel_name: str | None = None
    program: str | None = None
    period_start: date | None = None
    current_theme: str | None = Field(None, description="The theme already on the run (for example pre-filled from the backlog).")
    ideas: list[ThemeIdea] = []
    backlog_path: str | None = None
    can_act: bool = False
    has_agent: bool = Field(False, description="The sequence has an agent Draft step, so 'start the draft' applies.")
    start_blocked: str | None = Field(None, description="Why the agent cannot start now (switched off, slot not ready), in plain words.")


class ThemeAndStart(BaseModel):
    backlog_item_id: uuid.UUID | None = Field(None, description="An idea from the channel's Up next.")
    own_theme: str | None = Field(None, max_length=2000, description="Or the person's own words.")
    confirm_paid: bool = Field(False, description="The person confirmed this is a paid Studio run. Without it the action is refused.")


class SkipPeriod(BaseModel):
    reason: str = Field(min_length=3, max_length=1000)
