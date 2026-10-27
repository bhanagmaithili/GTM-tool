from __future__ import annotations

import uuid

from pydantic import BaseModel


class MeRead(BaseModel):
    id: uuid.UUID
    email: str
    name: str
    role: str
    is_admin: bool
    impersonated_by: uuid.UUID | None
    capabilities: list[str]
    flags: list[str]
