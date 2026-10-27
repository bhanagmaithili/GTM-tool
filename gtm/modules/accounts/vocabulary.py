"""Account vocabularies: the same values and labels the legacy pages use."""
from __future__ import annotations

from gtm.platform.picklists import PicklistOption as O
from gtm.platform.picklists import register

STATUS_LABELS: dict[str, str] = {
    "cold": "Cold",
    "in_progress": "In Progress",
    "meeting_booked": "Meeting Booked",
    "meeting_done": "Meeting Done",
    "in_pipeline": "In Pipeline",
    "not_a_fit": "Not a Fit",
    "dnd": "DND",
    "reach_out_later": "Reach Out Later",
}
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
])  # fmt: skip
