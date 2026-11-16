"""The How it feeds tab as data: shipped defaults, edited by marketing admins without a release (Ask 24)."""
from __future__ import annotations

from pydantic import BaseModel, Field

from gtm.platform.schemas import PersonRef
from gtm.platform.types import UtcDatetime


class GuideBlock(BaseModel):
    key: str
    title: str
    note: str | None
    heads: list[str]
    rows: list[list[str]]
    edited: bool = Field(description="False while the block still reads from the shipped default.")
    updated_by: PersonRef | None
    updated_at: UtcDatetime | None


class Guide(BaseModel):
    blocks: list[GuideBlock]
    live: dict[str, str] = Field(description="Who owns what, live from the plan: each person's channels and open action items, by the first word of their row.")


class GuideChange(BaseModel):
    rows: list[list[str]] = Field(max_length=40, description="Every row of the block; each row has one cell per column and a first cell that is not empty.")
