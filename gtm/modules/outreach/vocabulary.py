"""The words campaigns use, in one place (spec section 21)."""
from __future__ import annotations

from typing import Literal

DRAFTER_SLOT = "outreach_drafter"
Channel = Literal["email", "linkedin_connect", "linkedin_message", "call_task", "reply_email", "reply_linkedin"]
CHANNEL_LABELS: dict[str, str] = {
    "email": "Email", "linkedin_connect": "LinkedIn connect", "linkedin_message": "LinkedIn message", "call_task": "Call", "reply_email": "Email reply", "reply_linkedin": "LinkedIn reply",
}  # fmt: skip
# The channels Studio writes words for. A call is a task with a button.
WRITTEN_CHANNELS = ("email", "linkedin_connect", "linkedin_message", "reply_email", "reply_linkedin")
LINKEDIN_CHANNELS = ("linkedin_connect", "linkedin_message", "reply_linkedin")
OPEN_DRAFT = ("draft", "approved", "scheduled", "held")
# A LinkedIn invite's limit.
CONNECT_NOTE_LIMIT = 200
DRAFT_BATCH = 25
# How many of a rep's edits the drafter learns from (spec 21.5).
STYLE_EXAMPLES = 20
REENROLL_AFTER_DAYS = 90
SHOWN_UPCOMING = 50

START_ACTION = "start_campaign"
FINISHED_ACTION = "campaign_finished"
SIGNAL_ACTION = "add_signal_touch"
TASK_SOURCE = "outreach"
