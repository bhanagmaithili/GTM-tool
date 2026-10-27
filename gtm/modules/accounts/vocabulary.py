"""Account vocabularies: the same values and labels the legacy pages use."""
from __future__ import annotations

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
