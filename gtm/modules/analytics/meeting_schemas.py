"""The two meeting columns and the list behind them (S-1.9)."""
from __future__ import annotations

import datetime as dt
import uuid
from typing import Literal

from pydantic import BaseModel, Field

MeetingKind = Literal["booked", "booked_in_period", "booked_future", "in_period", "in_period_booked", "in_period_earlier", "held", "no_show", "rescheduled"]


class OutreachMeetingCounts(BaseModel):
    """First meetings from outreach for one person: booked in the period, and with a date in it. Deal meetings are not counted."""

    booked: int = Field(0, description="Meetings booked (created) during the period.")
    booked_in_period: int = Field(0, description="Of those, meeting date inside the period.")
    booked_future: int = Field(0, description="Of those, meeting date after the period ends.")
    in_period: int = Field(0, description="Meetings whose date is inside the period.")
    in_period_booked: int = Field(0, description="Of those, booked in the period.")
    in_period_earlier: int = Field(0, description="Of those, booked earlier.")
    held: int = Field(0, description="Of those, held (completed).")
    no_show: int = Field(0, description="Of those, no-shows.")
    rescheduled: int = Field(0, description="Of those, rescheduled. A meeting still ahead, or never marked, is none of these.")


class OutreachMeeting(BaseModel):
    id: uuid.UUID
    title: str | None
    account: str | None
    account_id: uuid.UUID | None
    meeting_at: dt.datetime
    booked_at: dt.datetime
    type: str | None
    status: str | None
    deal_id: uuid.UUID | None
    deal: str | None
    touch: str = Field(description="The outbound step that led to it: channel, when and by whom.")
    ae: str | None
    sdr: str | None


class OutreachMeetings(BaseModel):
    total: int
    meetings: list[OutreachMeeting]
