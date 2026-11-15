"""The words and numbers of an event's account list: groups, how a company was matched, and the settings kept with the events."""
from __future__ import annotations

from typing import Any

from gtm.modules.dealcycle.vocabulary import EVENT_MEETING  # noqa: F401  (the booth meeting type, re-exported)

# The groups an account falls in for one event. Worked out from the CRM each time, never stored, so they can't go stale (plan section 3).
NEW, PROSPECTED, ACTIVE_DEAL, CUSTOMER, NOT_ATTENDING = "new_to_beacon", "already_prospected", "active_deal", "existing_customer", "not_attending_but_should"
GROUPS = (NEW, PROSPECTED, ACTIVE_DEAL, CUSTOMER, NOT_ATTENDING)
GROUP_LABELS = {NEW: "New to Beacon", PROSPECTED: "Already prospected", ACTIVE_DEAL: "Active deal", CUSTOMER: "Existing customer", NOT_ATTENDING: "Not attending but should"}

# How a row was tied to an account. "none" stays raw until a person decides; "near" is only ever a suggestion.
MATCH_KINDS = ("domain", "name", "manual", "near", "none")
SOURCES = ("import", "sweep", "not_attending", "manual")

# Kept with the other event settings (sourcing_settings.event_sweeps), so the numbers are data, not code.
DEFAULT_SETTINGS: dict[str, Any] = {"unowned_alert_weeks": 4, "unconfirmed_meetings_days": 2}
MAX_IMPORT_ROWS = 2000

