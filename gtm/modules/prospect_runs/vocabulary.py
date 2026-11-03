"""The words prospecting uses, and the numbers it works to (spec section 20)."""
from __future__ import annotations

from datetime import timedelta
from typing import Literal

SLOT = "prospecting"
# Finding or fixing one person is a single agent's job, not the workflow's (spec 29.3).
FIX_SLOT = "prospecting.fix"
# Partnerships finds its partners' people with its own workflow (spec 46.12); the results come back the same way.
PARTNER_SLOT = "partner.prospecting"
SLOTS = (SLOT, FIX_SLOT, PARTNER_SLOT)
VERIFY_EMAIL = "verify_email"
PERSON_MODES = frozenset({"fix_contact", "replace", VERIFY_EMAIL})
Mode = Literal["new", "reverify", "fix_contact", "replace"]
# These look at the whole account, so they set its state. The other two are about one person.
ACCOUNT_MODES = frozenset({"new", "reverify"})

BUYING_ROLES: dict[str, str] = {"economic_buyer": "Economic buyer", "champion": "Champion", "second_budget": "Second budget", "signer": "Signer", "adjacent": "Adjacent"}
BuyingRole = Literal["economic_buyer", "champion", "second_budget", "signer", "adjacent"]
PERSONA_MATCHES = frozenset({"core", "adjacent"})
EMAIL_GRADES = frozenset({"A", "B", "C", "D", "F"})
# Lower grades are kept, and marked do not send.
SENDABLE_GRADES = frozenset({"A", "B"})
PHONE_TYPES = frozenset({"mobile", "direct", "hq"})

TARGET_COUNT = 8
MIN_READY = 3
REVERIFY_AFTER = timedelta(days=60)
REJECT_SUPPRESS_DAYS = 180
# 20 accounts an hour.
BACKFILL_GAP = timedelta(minutes=3)
PLAN_BATCH = 20

CONFLICTS_KEY = "prospecting_conflicts"
WRITTEN_KEY = "prospecting_written"
PROSPECTING_KEY = "prospecting"
STUDIO_SOURCE = "studio"
