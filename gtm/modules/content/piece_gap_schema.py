"""The AI answers gap a piece closes, as a piece shows it. Its own small module: schemas.py imports it, so it imports nothing from the content package."""
from __future__ import annotations

import uuid
from datetime import date

from pydantic import BaseModel, Field


class PieceGap(BaseModel):
    """The AI answers gap this piece was made to close (a finding of the AI answers audit): what AI engines are asked and who they cite instead."""

    id: uuid.UUID
    question: str = Field(description="The question (prompt) that cites a competitor and not Beacon: the gap's title.")
    engine: str | None = Field(None, description="The AI engine that was asked.")
    cited_instead: list[str] = Field(default_factory=list, description="Who the engine cites instead of Beacon.")
    first_seen: date | None = Field(None, description="The day the gap was first seen, in IST.")
    seen_weeks: int | None = Field(None, description="How many weeks the gap has been seen.")
    url: str = Field(description="Where the gap is shown: the AI answers page.")
