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
    view_only: bool = Field(False, description="Viewing as someone without leave to change things as them: every write is refused.")
    capabilities: list[str]
    personal_capabilities: list[str] = []
    flags: list[str]
    workspaces: list[str] = Field(default_factory=lambda: ["sales"], description="Where you can work: sales, and partner with Partnerships (spec 46.1).")
    home_workspace: str = Field("sales", description="Where you open: the one you last chose, else Partnerships for people given it personally "
                                "(the partnerships team) and Sales for everyone else (spec 46.3).")


class Preference(BaseModel):
    """One of your saved preferences; value is null until you've set it."""

    key: str
    value: Any = None


class PreferenceWrite(BaseModel):
    value: Any
