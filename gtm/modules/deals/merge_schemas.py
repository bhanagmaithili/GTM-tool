"""What the deal-merge endpoints send and take."""
from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel


class MergeIn(BaseModel):
    other_id: uuid.UUID


class MergeDealRef(BaseModel):
    id: uuid.UUID
    name: str
    stage: str


class MergePreview(BaseModel):
    survivor: MergeDealRef
    other: MergeDealRef
    moves: dict[str, int]
    fills: list[str]
    undo_days: int


class MergeView(BaseModel):
    id: uuid.UUID
    survivor_id: uuid.UUID
    loser_id: uuid.UUID
    survivor_name: str | None = None
    other_name: str | None = None
    merged_by: str | None = None
    merged_at: datetime
    undo_until: datetime
    undone_at: datetime | None = None
    can_undo: bool
    moved: dict[str, int]
