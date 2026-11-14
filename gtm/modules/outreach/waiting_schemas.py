"""What a rep sees about people who haven't started a campaign yet."""
from __future__ import annotations

import uuid
from datetime import date

from pydantic import BaseModel, Field


class WaitingHeld(BaseModel):
    """A campaign that hasn't started, and why it isn't just room: Not a fit, a rejected person, an account on hold, a campaign not live, or a start date."""
    enrollment_id: uuid.UUID
    contact_id: uuid.UUID
    name: str | None
    account: str | None
    kind: str = Field(description="not_a_fit, account_hold, campaign_off or other: what kind of reason it is, for grouping.")
    key: str = Field(description="The reason as it reads now. Sent back with End campaign so a stale page can't end someone whose reason changed.")
    note: str = Field(description="Why it won't start, in the rep's words.")


class StartsLater(BaseModel):
    """Someone only scheduled to start later (a start date, nothing else holding them): not a to-do, shown in Upcoming."""
    enrollment_id: uuid.UUID
    contact_id: uuid.UUID
    name: str | None
    account: str | None
    starts_on: date
    key: str
    note: str = Field(description="Why they start then, in the rep's words.")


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
