"""LinkedIn sending through Watchtower (spec 36): what an item on the queue can be, and how far a rep may go in a day."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

CONNECT, MESSAGE = "connect", "message"
AUTO, ASSISTED, OFF = "auto", "assisted", "off"
MODES = (AUTO, ASSISTED, OFF)

APPROVED, PICKED, CANCELLED = "approved", "picked", "cancelled"
SENT, ALREADY_CONNECTED, NOT_CONNECTED, PROFILE_NOT_FOUND = "sent", "already_connected", "not_connected", "profile_not_found"
SKIPPED_BY_REP, LIMIT_REACHED, BLOCKED, FAILED = "skipped_by_rep", "limit_reached", "blocked", "failed"
ACK_STATUSES = (SENT, ALREADY_CONNECTED, NOT_CONNECTED, PROFILE_NOT_FOUND, SKIPPED_BY_REP, LIMIT_REACHED, BLOCKED, FAILED)
OPEN = (APPROVED, PICKED)

ACCEPTED, REPLY, WITHDRAWN = "accepted", "reply", "withdrawn"
EVENT_TYPES = (ACCEPTED, REPLY, WITHDRAWN)
HEALTH_TYPES = ("warning", "captcha", "restricted", "limit_page", "failures")

DEFAULTS: dict[str, Any] = {
    # Off until someone turns it on: the kill switch ships closed, so nothing can send before the first test.
    "enabled": False,
    "daily_connect_cap": 15, "weekly_connect_cap": 70, "daily_message_cap": 30, "min_delay_s": 45, "max_delay_s": 120, "break_after_min": 8, "break_after_max": 12, "break_min_s": 300, "break_max_s": 600,
    "hours_start": "08:00", "hours_end": "18:00", "pending_invite_cap": 400, "withdraw_after_days": 21, "min_version": "0.3.3",
    # Where reps download Watchtower, which version that file is, and what's new in it. Only an admin sets these: no link is built in (spec 42.5).
    "download_link": None, "download_version": None, "download_notes": None,
    # Mark sent on LinkedIn is checked by Watchtower before a campaign moves on (verify.py). Off until Watchtower acks verify items.
    "verify_mark_sent": False,
}  # fmt: skip
HARD_MAX = {"daily_connect_cap": 25, "weekly_connect_cap": 90, "daily_message_cap": 40}
MIN_DELAY_FLOOR = 30

PAUSE_FOR = timedelta(hours=24)
FAILURES_BEFORE_PAUSE = 3
# Watchtower took it and never said what happened: the tab closed, so it can be taken again.
PICK_GOES_STALE = timedelta(minutes=30)
UNSENT_AFTER_WORKING_DAYS = 3
NO_POLL_NUDGE = timedelta(hours=1)
# A temporary failure goes again at least this long after, up to this many tries, and then it's the rep's (spec 40.6).
MAX_TRIES = 3
RETRY_AFTER = timedelta(minutes=30)
# Versions before this missed Connect links on LinkedIn's new profile page, so their "not connected" can't be believed (spec 40.2).
CONNECT_FIXED_IN = "0.3.3"

# Watchtower 0.3.9 and later reads the rep's own LinkedIn and no longer sends (Rakesh, 5 Nov): the rep sends by hand, presses Mark sent, Watchtower checks.
WAITING_NOTE = "Send this on LinkedIn yourself: Open link, send it, then press Mark sent. Watchtower checks that it went."
# Interim Mark sent on a connection request (3 Nov 2026): Watchtower checks LinkedIn before the step counts as done.
MARKED_NOTE = "Watchtower will check LinkedIn for your invitation. If it is there, the step is marked done."
CONFIRMED_EARLIER = "Sent on LinkedIn by the rep earlier, confirmed by Watchtower"
NOT_FOUND_NOTE = "Marked sent, but Watchtower found no invitation and sent it now"
# In the activity's metadata as "marked": what Watchtower found for a step the rep marked sent.
CONFIRMED_VIA, NOT_FOUND_VIA = "confirmed_earlier", "not_found_sent_now"
NOT_SENT_NOTE = "Not marked sent in 3 working days. Send it on LinkedIn and press Mark sent, or skip it."
NO_PROFILE_NOTE = "They have no LinkedIn profile on file. Send it by hand, or skip it."
# Notes stored on steps before the wording changed: the card shows today's words for them.
OLD_NOTES = {
    "Waiting for Watchtower to send it from your LinkedIn.": WAITING_NOTE,
    "Watchtower will check LinkedIn. If your invitation is already there, the step is marked done. If it isn't, Watchtower sends this note now.": MARKED_NOTE,
    "Not sent yet: Watchtower hasn't sent this in 3 working days. Approve it again, or skip it.": NOT_SENT_NOTE,
    "They have no LinkedIn profile on file, so Watchtower can't send this. Send it by hand, or skip it.": NO_PROFILE_NOTE,
}
BLOCKED_NOTE = "Not queued: outside production, Watchtower only sends to listed test addresses."
RETRIED_NOTE = "Retried after a Watchtower fix."


def current_note(note: str | None) -> str | None:
    """A stored send note in today's words: the old ones describe Watchtower sending, which it no longer does."""
    return OLD_NOTES.get(note, note) if note else note
