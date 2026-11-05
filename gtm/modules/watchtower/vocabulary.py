"""What Watchtower and Signado signals can be, and what makes one matter (spec 14.2 and 14.4)."""
from __future__ import annotations

import re
from typing import Literal, get_args

SignalType = Literal["job_change", "promotion", "left_company", "post", "comment", "news", "account_growth", "layoffs", "talent_move", "profile_view", "intent", "other"]
SIGNAL_TYPES: frozenset[str] = frozenset(get_args(SignalType))
# Someone leaving, or a company shrinking, is a signal against rather than for.
NEGATIVE_TYPES = frozenset({"left_company", "layoffs"})
STRONG_TYPES = frozenset({"job_change", "promotion", "left_company", "talent_move"})
CHAMPION_MOVES = frozenset({"job_change", "left_company"})
PAIN_KEYWORDS = re.compile(r"\b(implementation|onboarding|time to value|backlog|professional services|go[- ]live|migration)", re.IGNORECASE)
# The competitor pages Signado monitors. The monitors themselves live in Signado.
COMPETITORS = ("rocketlane", "guidecx", "kantata", "certinia")

QueueStatus = Literal["pending", "saved", "already_saved", "saved_no_list", "not_found", "no_save_button", "failed"]
AckStatus = Literal["saved", "already_saved", "saved_no_list", "not_found", "no_save_button", "failed"]
# Segments whose key people go on an AE's Sales Navigator list.
QUEUE_SEGMENTS = ("active", "hot", "client")
RETRYABLE = ("failed", "no_save_button")
MAX_ATTEMPTS = 3
RETRY_AFTER_DAYS = 2
# Saves that really touched Sales Navigator, so they count against the cap.
COUNTED_SAVES = ("saved", "saved_no_list")
UNMATCHED_KEEP_DAYS = 30

# A Sales Navigator signal on an account only Partnerships works, left for its partner AE in My day. One of the tasks "for a person", so
# it lists whatever ENABLE_SYSTEM_TASKS says (off in production); Sales' signals reach reps through Engage on LinkedIn instead.
PARTNER_SIGNAL_ACTION = "partner_signal"

DEFAULT_SALESNAV: dict[str, object] = {"enabled": True, "save_cap": 50, "max_alert_pages": 3, "list_name": "Beacon Watch", "min_delay_s": 20, "max_delay_s": 45}
MAX_CALIBRATION_BYTES = 1_000_000
