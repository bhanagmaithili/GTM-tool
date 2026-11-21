"""The Activity tab's whole-team line (R4.8)."""
from __future__ import annotations

from pydantic import BaseModel


class TeamLine(BaseModel):
    """The whole team's funnel in one line (R4.8): everyone on the plan, people who have left and the touches nobody's number holds. Each number opens the list it counts."""

    accounts_touched: int = 0
    reached: int
    calls: int
    connected: int
    emails: int
    email_replies: int
    email_positive: int
    email_negative: int
    linkedin_connects: int
    accepted: int
    linkedin_messages: int
    linkedin_replies: int
    linkedin_positive: int
    linkedin_negative: int
    responded: int
    responded_positive: int
    responded_negative: int
    meetings: int
