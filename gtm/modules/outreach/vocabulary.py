"""The words campaigns use, in one place (spec section 21)."""
from __future__ import annotations

import re
from typing import Literal

DRAFTER_SLOT = "outreach_drafter"
# Partnerships' own drafter (46.7, 46.12): partner drafts wait for it, and never go to the sales one (Rakesh, 3 Nov).
PARTNER_DRAFTER_SLOT = "partner.outreach_drafter"
DRAFTER_SLOTS = {"sales": DRAFTER_SLOT, "partner": PARTNER_DRAFTER_SLOT}
Channel = Literal["email", "linkedin_connect", "linkedin_message", "call_task", "reply_email", "reply_linkedin", "whatsapp", "imessage", "video_pitch"]
CHANNEL_LABELS: dict[str, str] = {
    "email": "Email", "linkedin_connect": "LinkedIn connect", "linkedin_message": "LinkedIn message", "call_task": "Call", "reply_email": "Email reply", "reply_linkedin": "LinkedIn reply",
    "whatsapp": "WhatsApp", "imessage": "iMessage", "video_pitch": "Video pitch",
}  # fmt: skip
# Sent by the rep by hand from their own phone or app: a card with the message to copy and Mark sent. Never approved, never sent by the CRM, never checked.
HAND_CHANNELS = ("whatsapp", "imessage", "video_pitch")
# The channels Studio writes words for. A call is a task with a button.
WRITTEN_CHANNELS = ("email", "linkedin_connect", "linkedin_message", "reply_email", "reply_linkedin")
LINKEDIN_CHANNELS = ("linkedin_connect", "linkedin_message", "reply_linkedin")
REPLY_EMAIL = "reply_email"
REPLY_CHANNELS = (REPLY_EMAIL, "reply_linkedin")
# What goes through an outreach inbox.
EMAIL_CHANNELS = ("email", REPLY_EMAIL)
OPEN_DRAFT = ("draft", "approved", "scheduled", "held", "checking")  # checking: marked sent, Watchtower looking (linkedin_send/verify.py)
# A LinkedIn invite's limit.
CONNECT_NOTE_LIMIT = 200
# Each draft is its own agent call (spec 29.3).
DRAFT_BATCH = 1
# How many of a rep's edits the drafter learns from (spec 21.5).
STYLE_EXAMPLES = 20
REENROLL_AFTER_DAYS = 90
SHOWN_UPCOMING = 50

# How long an inbox warms up outside the CRM before it can send campaign email (spec 22.2).
WARMUP_DAYS = 21
# A random gap between two sends from one inbox (spec 22.3).
SEND_GAP_MINUTES = (3, 8)
# Inbox health, over the last week (spec 22.4). The rate itself is in Settings → Outreach.
HEALTH_WINDOW_DAYS = 7
# How many sends an inbox needs in the window before its bounce rate can pause it, unless Settings > Outreach says otherwise (Rakesh, 12 Nov: 50, was 20).
HEALTH_MIN_SENDS = 50
MAX_SEND_ATTEMPTS = 3
# A worker took it this long ago and never said what happened, so it may or may not have gone.
CLAIM_STALE_MINUTES = 15
MAX_LINKS = 1
INBOX_ACTIVE = "active"
INBOX_WARMING = "warming"
INBOX_PAUSED = "paused"
INBOX_DISCONNECTED = "disconnected"
# An alias found in the rep's Gmail (alias_find): listed, never sending, no warm-up running, until the rep turns it on.
INBOX_FOUND = "found"
# Not one of the rep's identities yet: doesn't count towards their limit, isn't offered as a From, isn't anyone's mail to route.
NOT_IN_USE = (INBOX_DISCONNECTED, INBOX_FOUND)
BOUNCE_HOLD = "Their email bounced. Prospecting is looking for a new one."
ELSEWHERE_HOLD = "Their email is at another company, so they may have left. Check before you reach out."
GRADE_HOLD = "Their email can't be sent to: it isn't graded A or B."

# A reply, and what the rep does about it (spec 24).
REPLY_SLOT = "reply_agent"
PARTNER_REPLY_SLOT = "partner.reply_agent"
REPLY_SLOTS = {"sales": REPLY_SLOT, "partner": PARTNER_REPLY_SLOT}
REPLY_HOLD = "Reply waiting for your decision"
REPLY_KEY = "reply:"
REPLY_CATEGORIES: dict[str, str] = {
    "interested": "Interested", "meeting_request": "Wants a meeting", "question": "Has a question", "objection": "An objection", "not_now": "Not now", "referral": "Referred someone", "wrong_person": "Wrong person", "out_of_office": "Out of office", "opt_out": "Opted out", "other": "Something else",
}  # fmt: skip
# What a reply means for the touch it answers (spec 37.3). Anything else leaves that touch sent, with no response read into it.
TOUCH_OUTCOMES = {"interested": "positive", "meeting_request": "positive", "question": "positive", "referral": "positive", "wrong_person": "negative", "opt_out": "negative"}
REPLY_ACTIONS = ("pause_campaign", "continue", "reschedule_after", "create_referral_contact", "mark_meeting_booked", "replace_contact")
OPTED_OUT_ACTION = "reply_opted_out"
_LINK = re.compile(r"https?://\S+|\bwww\.\S+", re.I)


def link_count(text: str | None) -> int:
    return len(_LINK.findall(text or ""))


START_ACTION = "start_campaign"
FINISHED_ACTION = "campaign_finished"
SIGNAL_ACTION = "add_signal_touch"
TASK_SOURCE = "outreach"

# Why a rep paused a campaign (spec 30.2).
PAUSE_REASONS: dict[str, str] = {
    "replied_handling_personally": "Replied, handling it personally", "replied_not_now": "Replied: not now", "replied_not_interested": "Replied: not interested", "meeting_booked": "Meeting booked",
    "in_active_conversation_elsewhere": "In conversation elsewhere", "wrong_person": "Wrong person", "referred_to_someone_else": "Referred to someone else", "contact_left_company": "Left the company",
    "account_on_hold": "Account on hold", "do_not_contact": "Do not contact", "other": "Other",
}  # fmt: skip
RESUME_ACTION = "resume_campaign"
