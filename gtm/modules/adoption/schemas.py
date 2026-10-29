from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

Feature = Literal[
    "my_day", "accounts", "account_page", "prospects", "prospect_page", "deals", "deal_page", "meetings", "meeting_page", "tasks", "inbox",
    "sequences", "analytics", "plan", "marketing", "data_room", "settings",
]  # fmt: skip


class FeatureOpened(BaseModel):
    feature: Feature


class FeatureUse(BaseModel):
    key: str
    label: str
    group: Literal["Pages", "AI"]
    people: int = Field(description="Different people who used it in the period.")
    by_role: dict[str, int] = Field(description="Those people by role.")
    days: int = Field(description="Person-days: each person counts once a day they used it.")


class AdoptionReport(BaseModel):
    days: int
    since: date
    team: dict[str, int] = Field(description="Active people by role, to read each count against.")
    tracked_since: date | None = Field(description="The first day pages were counted; AI features count from their own records.")
    features: list[FeatureUse] = Field(description="Most-used first; features nobody used are listed too, last.")
