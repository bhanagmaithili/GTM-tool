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
    "download_link": "https://drive.google.com/file/d/1sDPDzCi0wio9W88NZtODoYUSyl7Xr4pw/view",
}  # fmt: skip
HARD_MAX = {"daily_connect_cap": 25, "weekly_connect_cap": 90, "daily_message_cap": 40}
MIN_DELAY_FLOOR = 30

PAUSE_FOR = timedelta(hours=24)
FAILURES_BEFORE_PAUSE = 3
# Watchtower took it and never said what happened: the tab closed, so it can be taken again.
PICK_GOES_STALE = timedelta(minutes=30)
UNSENT_AFTER_WORKING_DAYS = 3
NO_POLL_NUDGE = timedelta(hours=1)
MAX_TRIES = 2
# Versions before this missed Connect links on LinkedIn's new profile page, so their "not connected" can't be believed (spec 40.2).
CONNECT_FIXED_IN = "0.3.3"

WAITING_NOTE = "Waiting for Watchtower to send it from your LinkedIn."
NOT_SENT_NOTE = "Not sent yet: Watchtower hasn't sent this in 3 working days. Approve it again, or skip it."
STOPPED_NOTE = "LinkedIn stopped this one, so it wasn't sent. Approve it again, or skip it."
FAILED_NOTE = "Watchtower couldn't send this one. Approve it again, or skip it."
NO_PROFILE_NOTE = "They have no LinkedIn profile on file, so Watchtower can't send this. Send it by hand, or skip it."
BLOCKED_NOTE = "Not queued: outside production, Watchtower only sends to listed test addresses."
RETRIED_NOTE = "Retried after a Watchtower fix."
