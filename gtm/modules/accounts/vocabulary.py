"""Account vocabularies: the same values and labels the legacy pages use."""
from __future__ import annotations

from datetime import timedelta

from gtm.platform.picklists import PicklistOption as O
from gtm.platform.picklists import FieldMeta, register

STATUS_LABELS: dict[str, str] = {
    "cold": "Cold",
    "in_progress": "In Progress",
    "meeting_booked": "Meeting Booked",
    "meeting_done": "Meeting Done",
    "in_pipeline": "In Pipeline",
    "not_a_fit": "Not a Fit",
    "dnd": "DND",
    "reach_out_later": "Reach Out Later",
    "customer": "Customer",
}
# What a person decides about an account. These are stored, and nothing overwrites them. Every other status is worked out
# each time it's read (accounts/lifecycle.py), so anything else still stored is ignored.
DECISION_STATUSES = frozenset({"not_a_fit", "dnd", "reach_out_later", "cold"})
CUSTOMER_STATUS = "customer"
# The task that asks someone when an event contradicts their decision.
REVIEW_STATUS_ACTION = "review_account_status"
# Parked accounts: hidden from the default list, still reachable by search,
# filter or link. reach_out_later is deliberately not parked.
INACTIVE_STATUSES = frozenset({"not_a_fit", "dnd"})
REASON_REQUIRED_STATUSES = frozenset({"not_a_fit", "reach_out_later", "dnd"})
REASON_MIN_LENGTH = 5

TIER_LABELS: dict[str, str] = {"hot": "Hot", "warm": "Warm", "monitor": "Monitor", "cold": "Cold"}

DISPOSITION_LABELS: dict[str, str] = {
    "working": "Working",
    "interested": "Interested",
    "nurture": "Nurture",
    "not_interested": "Not Interested",
    "bad_fit": "Bad Fit",
    "do_not_target": "Do Not Target",
}
ENGAGED_DISPOSITIONS = frozenset({"working", "interested"})

LANE_LABELS: dict[str, str] = {
    "warm_intro": "Warm Intro",
    "event_follow_up": "Event Follow-up",
    "cold_operator": "Cold Operator",
    "cold_strategic": "Cold Strategic",
}

# Filter token for "no value", shared with the legacy filters.
EMPTY = "__empty__"
UNASSIGNED = "__unassigned__"
UNSET_STATUS = "unset"

# Imported accounts whose website couldn't be resolved get a placeholder domain.
UNRESOLVED_DOMAIN_SUFFIX = ".unknown"
# An Agency account the migration checked and left with Agency (spec 31.8).
AGENCY_TAG = "agency_2026"

# The account status picklist (labels and colours the workspace may change).
# "parks" and "requires_reason" mirror the sets above, which the legacy app
# enforces too, so they stay fixed until account status writes move to v2.
STATUSES = register("account", "status", [
    O(value="cold", label="Cold"),
    O(value="in_progress", label="In Progress", color="blue"),
    O(value="meeting_booked", label="Meeting Booked", color="purple"),
    O(value="meeting_done", label="Meeting Done", color="teal"),
    O(value="in_pipeline", label="In Pipeline", color="green"),
    O(value="not_a_fit", label="Not a Fit", color="red", flags={"parks": True, "requires_reason": True}),
    O(value="dnd", label="DND", color="red", flags={"parks": True, "requires_reason": True}),
    O(value="reach_out_later", label="Reach Out Later", color="amber", flags={"requires_reason": True}),
    O(value="customer", label="Customer", color="green"),
], FieldMeta(title="Account statuses", description="Where an account stands. The CRM's rules still check these values, and which ones park an account or need a reason, so those stay as they are.", fixed=True))  # fmt: skip

# Recotap's account journey, earliest first (its own stages; a live deal's stage maps onto them).
JOURNEY_STAGES = ("Unaware", "Aware", "Consideration", "Opportunity", "Customer")
# Recotap intent scores run 0-100 (0: not scored yet). The classic app's cut-offs, so both read the same.
INTENT_HOT, INTENT_WARM = 72, 45
INTENT_LEVELS = ("hot", "warm", "cold")


def engagement_of(score: int | None) -> str | None:
    """Hot, warm or cold from a Recotap score, or None when Recotap hasn't scored the account."""
    if score is None or score <= 0:
        return None
    return "hot" if score >= INTENT_HOT else "warm" if score >= INTENT_WARM else "cold"

# An account nobody has called, emailed or messaged for this long has gone quiet.
QUIET_AFTER = timedelta(days=14)
