"""The confirmation an account's move between Sales and Partnerships shows (move_sides.py)."""
from __future__ import annotations

import uuid

from pydantic import BaseModel, Field

from gtm.modules.sourcing.schemas import AccountIds


class MoveDeal(BaseModel):
    id: uuid.UUID
    name: str
    stage: str
    side: str = Field(description="The workspace the deal is in. It stays there.")


class MovePreview(BaseModel):
    """What the confirmation says before an account moves between Sales and Partnerships."""

    id: uuid.UUID
    company_name: str
    from_side: str
    to_side: str
    message: str
    motions: list[str]
    default_motion: str
    current_motion: str | None
    people: int
    open_campaigns: int
    open_drafts: int
    open_deals: list[MoveDeal]
    note: str | None = None


class AssignPreview(AccountIds):
    ae_id: uuid.UUID
