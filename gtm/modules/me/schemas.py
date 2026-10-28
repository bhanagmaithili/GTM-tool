from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel, Field


class MeRead(BaseModel):
    id: uuid.UUID
    email: str
    name: str
    role: str
    is_admin: bool
    impersonated_by: uuid.UUID | None
    capabilities: list[str]
    flags: list[str]
    in_team: bool = Field(description="False for the agency: it sees only its own accounts and prospects, and never deals or team pages.")


class Preference(BaseModel):
    """One of your saved preferences; value is null until you've set it."""

    key: str
    value: Any = None


class PreferenceWrite(BaseModel):
    value: Any
