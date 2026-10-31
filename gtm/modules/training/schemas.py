from __future__ import annotations

import uuid
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from gtm.platform.types import UtcDatetime


class ReleaseView(BaseModel):
    id: uuid.UUID
    version: str
    released_at: UtcDatetime
    title: str
    notes: dict[str, str] = Field(description="What changed, by persona.")
    simulation_ids: list[str] = Field(description="All of this release's simulations.")
    mine: list[str] = Field(description="The ones meant for this person, by their persona.")
    required: bool
    required_by: date | None


class SimulationStatus(BaseModel):
    simulation_id: str
    status: Literal["not_started", "in_progress", "completed"]
    completed_at: UtcDatetime | None


class TrainingHome(BaseModel):
    personas: list[str]
    releases: list[ReleaseView] = Field(description="Newest first.")
    statuses: list[SimulationStatus]
    whats_new: list[ReleaseView] = Field(description="What to pop up at this login.")
    has_new: bool = Field(description="Something's still to do, which puts a dot on the Training menu.")
    required: list[str] = Field(description="Required simulations this person hasn't completed.")


class ProgressBody(BaseModel):
    simulation_id: str = Field(min_length=1, max_length=64)
    simulation_version: str = Field(min_length=1, max_length=16)
    mode: Literal["show_me", "let_me_try"]
    started_at: UtcDatetime
    completed: bool = False
    steps_completed: int = Field(0, ge=0, le=1000)
    branches_tried: list[str] = Field(default_factory=list, max_length=100)
    wrong_clicks: dict[str, int] = Field(default_factory=dict)


class UserRow(BaseModel):
    user_id: uuid.UUID
    name: str
    role: str
    completed: list[str]
    outstanding: list[str]


class SimulationRow(BaseModel):
    simulation_id: str
    started: int
    completed: int


class ReleaseRow(BaseModel):
    version: str
    title: str
    required: bool
    people: int
    done: int


class WrongStep(BaseModel):
    simulation_id: str
    step: str
    wrong_clicks: int


class TrainingReport(BaseModel):
    users: list[UserRow]
    simulations: list[SimulationRow]
    releases: list[ReleaseRow]
    wrong_steps: list[WrongStep] = Field(description="The steps people click wrongly most often.")
