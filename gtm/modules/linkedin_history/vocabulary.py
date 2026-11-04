"""The contract with Watchtower 0.3.7 (spec 48.3, /data/handover/48.3-history-import-contract.md, confirmed by Claude 4 Nov)."""
from __future__ import annotations

import re

MIN_CLIENT = "0.3.6"
MAX_CONVERSATIONS = 100
MAX_MESSAGES_PER_THREAD = 30
BATCH_SIZE = 10
MAX_TEXT = 8000
MAX_BODY_BYTES = 2_000_000
SOURCE = "linkedin_history"
SWITCH = "history_enabled"
# A run is open from its request until its last batch is in.
REQUESTED, RUNNING, PAUSED, STOPPED, DONE = "requested", "running", "paused", "stopped", "done"
OPEN = (REQUESTED, RUNNING, PAUSED, STOPPED)
# Watchtower's reasons. These two only wait; the others stop it for now.
PAUSES = ("outside_hours", "sending_in_progress")
STOP_REASONS = ("warning", "checkpoint", "outside_hours", "not_own_account", "sending_in_progress")
# What a received message says when they want no more. It only ever asks the rep; it never sets do not contact.
OPT_OUT = re.compile(
    r"\b(not interested|no longer interested|remove me|unsubscribe|stop (messaging|contacting|emailing) me|"
    r"(please )?(do not|don't) (contact|message|email) me|take me off|no thanks,? please (don't|do not))\b",
    re.IGNORECASE,
)
