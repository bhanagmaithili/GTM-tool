from __future__ import annotations

import uuid
from typing import Any

from pydantic import BaseModel


class MeRead(BaseModel):
    id: uuid.UUID
    email: str
    name: str
    role: str
    is_admin: bool
    impersonated_by: uuid.UUID | None
    capabilities: list[str]
    personal_capabilities: list[str] = []
    flags: list[str]


class Preference(BaseModel):
    """One of your saved preferences; value is null until you've set it."""

    key: str
    value: Any = None


class PreferenceWrite(BaseModel):
    value: Any
