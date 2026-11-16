"""The segments intent tracking works in (spec 15.1) and the defaults for how often it checks them (15.4)."""
from __future__ import annotations

from datetime import date, timedelta

SLOT = "intent.tracking"
# The Partnerships workflow "Partner Intent 1" (Studio). The CRM queues it for rows whose workspace is partner, behind partner_intent_enabled.
PARTNER_SLOT = "partner.intent"
SLOTS = {"sales": SLOT, "partner": PARTNER_SLOT}
MARKETING_NOTES = 5
JUNK_TAG = "junk_marketing_lead"
MQL_STAGE = "new_stage_18"

ACTIVE_STAGES = frozenset({MQL_STAGE, "discovery_scheduled", "discovery_done", "demo_scheduled", "demo_done", "qualified_lead", "poc_agreed", "poc_wip", "poc_done", "commercial_negotiation", "msa_review"})
HOT_STAGES = frozenset({"reprospect", "nurture", "backlog"})
# A deal in one of these sits in the watchlist through its company; these are what deals and backlog rows can become.
SEGMENT_ORDER = ("active", "hot", "warm", "longtail", "client")
# Moving into one of these makes a check due at once. Longtail and clients wait for their turn or a trigger.
CHECKED_SEGMENTS = frozenset({"active", "hot", "warm"})
# Every segment has a scheduled check: no stage is left out (Rakesh, 4 Nov). The nightly cap and SEGMENT_ORDER decide who goes first.
SCHEDULED_SEGMENTS = frozenset(SEGMENT_ORDER)
SWEPT_SEGMENTS = frozenset({"active", "hot", "warm", "longtail"})

# A trigger nobody's checked in this long stops moving the account up: it waits for its turn, its signals still go to the check (4 Nov).
# Read time only: the flag stays on the row until a check clears it, so nothing is rewritten.
TRIGGER_FRESH_DAYS = 7
# Whether a new email click or a Recotap visit moves an account up the queue. Rakesh, 4 Nov: "Yes, keep them". False would store
# them as signals for its next check without flagging it (they made 538 of the 628 flags on 3 and 4 Nov; the 7-day expiry handles that).
MINOR_EVENTS_FLAG = True
MINOR_EVENTS = frozenset({"email_click", "visit"})

HOT_WHEN_REVISIT_WITHIN_DAYS = 30
RECENT_CLOSED_LOST_DAYS = 365
# A company new to the watchlist counts as newly entering only if it really moved lately: the first run isn't hundreds of triggers.
ENTERED_RECENTLY_DAYS = 2
SIGNALS_PER_ITEM = 15
PREVIOUS_SIGNALS = 5
KEY_PEOPLE = 5
KEY_PEOPLE_AT_LEAST = 3

DEFAULT_INTENT: dict[str, object] = {
    "enabled": False, "marketing_signals_enabled": False, "content_reply_owner_id": None, "partner_intent_enabled": False, "partner_nightly_cap": 40, "run_time": "04:00", "timezone": "America/Los_Angeles", "nightly_cap": 60, "min_gap_active": 3, "min_gap_other": 7,
    "hot_every_days": 7, "warm_every_days": 30, "longtail_every_days": 90, "client_every_days": 90, "active_weekdays": [0, 3], "batch_items": 25, "batch_size": 2,
}  # fmt: skip

SEVERITY_FOR_ALERT = {"deal_risk": "risk", "deal_acceleration": "acceleration", "buying_signal": "buying", "champion_moved": "champion"}


def is_watching(keep_watching: str | None, watch_until: date | None, today: date) -> bool:
    """What the stage note said: "no" until someone changes it, "until" through that day."""
    if keep_watching == "no":
        return False
    return not (keep_watching == "until" and watch_until is not None and watch_until < today)


def segment_of_deal(stage: str, group: str | None, entered: date | None, revisit_date: date | None, today: date) -> str | None:
    """Which segment a live deal puts its company in, or None for a stage we don't watch."""
    if stage in ACTIVE_STAGES:
        return "active"
    if stage in HOT_STAGES:
        return "hot"
    if stage == "on_hold":
        return "hot" if revisit_date and revisit_date <= today + timedelta(days=HOT_WHEN_REVISIT_WITHIN_DAYS) else "warm"
    if stage == "cold":
        return "warm"
    if stage == "closed_lost":
        return "warm" if entered and today - entered < timedelta(days=RECENT_CLOSED_LOST_DAYS) else "longtail"
    if stage in ("not_a_fit", "churned"):
        return "longtail"
    if stage == "closed_won":
        return "client"
    # A stage the workspace added: an open one is being worked.
    return "active" if group == "active" else None


# Marketing engagement signals (M3, 15 Nov 2026): what the marketing tools push in, stored as intent signals with source "marketing".
MARKETING_SOURCE = "marketing"
MARKETING_TRIGGER = "marketing_engagement"
MARKETING_TYPES = ("lead_form_filled", "event_attended", "ad_engagement", "newsletter_reply", "high_intent_page_visit", "post_reply")
MARKETING_STRENGTHS = ("weak", "medium", "strong")
DEFAULT_STRENGTH = {"lead_form_filled": "strong", "event_attended": "medium", "ad_engagement": "weak", "newsletter_reply": "medium", "high_intent_page_visit": "medium", "post_reply": "medium"}
STRONG_PAGE_WORDS = ("pricing", "demo", "contact", "book")
STRONG_EVENT_WORDS = ("demo", "hands-on", "hands on", "workshop")
MAX_MARKETING_EVENTS = 100
