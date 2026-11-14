"""The numbers the sidebar and My Day show for Review & send."""
from __future__ import annotations

from pydantic import BaseModel, Field


class ReviewCount(BaseModel):
    count: int
    hand_touches: int = Field(0, description="Of those, the WhatsApp, iMessage and Video pitch steps the rep does by hand: they're drafts on Review & send, not tasks on My Day.")
