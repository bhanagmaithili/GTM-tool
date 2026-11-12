"""What a rep sees about people who haven't started a campaign yet."""
from __future__ import annotations

import uuid

from pydantic import BaseModel, Field


class WaitingHeld(BaseModel):
    """A campaign that hasn't started, and why it isn't just room: Not a fit, a rejected person, an account on hold, a campaign not live, or a start date."""
    contact_id: uuid.UUID
    name: str | None
    account: str | None
    note: str = Field(description="Why it won't start, in the rep's words.")


class WaitingSummary(BaseModel):
    """What a rep's room comes to, said once above the people waiting for it."""
    note: str = Field(description="The whole sentence, in the rep's words: how many wait, what the inboxes send, and about how long at this pace.")
    per_day: int = Field(description="What the rep's inboxes can send today.")
    follow_ups: int = Field(description="Of that, the follow-ups already due today.")
    new_a_day: int = Field(description="New people that leaves room to start in a day.")
    days_to_clear: int | None = Field(None, description="About how many days until the last waiting person starts at this pace. Empty when nobody can start.")
    no_longer_holding: int = Field(0, description="Overdue follow-ups still waiting for the rep's approval that no longer hold room: more than 3 workspace days past due.")
    link: str = Field(description="Where the limits are changed.")
    link_label: str
