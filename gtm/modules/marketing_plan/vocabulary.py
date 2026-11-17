"""Words the Control panel uses, in one place. The lists are the requirement's (CP1 2.1 to 2.3); the plan's own rows are data, never here."""
from __future__ import annotations

VERDICTS = ("working", "too_early", "not_working")
VERDICT_LABELS = {"working": "Working", "too_early": "Too early to call", "not_working": "Not working yet"}

STATES = ("on_track", "at_risk", "stalled", "waiting_approval", "experiment", "planned", "not_started", "blocked", "parked", "built_off", "needs_build", "see_events")
STATE_LABELS = {
    "on_track": "On track", "at_risk": "At risk", "stalled": "Stalled", "waiting_approval": "Waiting approval", "experiment": "Experiment", "planned": "Planned",
    "not_started": "Not started", "blocked": "Blocked", "parked": "Parked", "built_off": "Built but off", "needs_build": "Needs build", "see_events": "See Events tab",
}
# The filter groups (4.3): Parked or blocked = parked, blocked, needs build; Planned = planned, not started; everything else runs.
PARKED_OR_BLOCKED = frozenset({"parked", "blocked", "needs_build"})
PLANNED = frozenset({"planned", "not_started"})


def group_of(state: str) -> str:
    return "parked" if state in PARKED_OR_BLOCKED else "planned" if state in PLANNED else "running"


WORKS_IN = {
    "content_sequence": "Content sequence (Sequences tab), steps in Review and send",
    "review_send": "Review and send (content item)",
    "my_day": "My day and Tasks",
    "email_sequences": "CRM email sequences (outreach)",
    "events_checklist": "Events checklist",
    "inbound": "Marketing inbound",
    "outside": "Outside the CRM, numbers pulled in",
    "signals": "Marketing signals",
}
# Whether the place the owner works in exists in the CRM today: the one piece of honest static data (keep it current as other sessions ship).
WORKS_IN_STATUS = {
    "content_sequence": "needs_build", "review_send": "needs_build", "my_day": "exists", "email_sequences": "exists", "events_checklist": "partly",
    "inbound": "exists", "outside": "needs_build", "signals": "exists",
}
WORKS_IN_STATUS_LABELS = {"exists": "Exists", "partly": "Partly built", "needs_build": "Needs build"}

PERIODS = ("week", "month", "quarter")
CAPABILITY = "marketing_admin"

REACHES = {"yes": "Yes", "partly": "Partly", "no": "No"}
# The lead fields a source can be mapped by: the tidied attribution fields, and the channel or form the lead came in on. "field=value".
KEY_FIELDS = ("utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term", "campaign", "asset", "channel", "form", "lead_type", "landing_page_url")

ITEM_TYPES = {"task": "Task", "content": "Content", "campaign": "Campaign", "event_checklist": "Event checklist item", "conversion_fix": "Conversion fix"}
ITEM_SOURCES = {"person": "Person", "audit_finding": "Audit finding", "sequence": "Sequence", "checklist": "Checklist"}
# Open statuses are the plan's own (stored in the task's payload); Needs approval and Done come from the task itself.
ITEM_STATUS_LABELS = {"todo": "To do", "in_review": "In review", "needs_approval": "Waiting for approval", "blocked": "Blocked", "ready_to_post": "Ready to post", "done": "Done"}

# An owner or approver can be a role instead of a person (Ask 2). Each is resolved per item to a real person, or sits on the admin queue until one is chosen.
ROLES = {
    "account_owner": "Account owner", "product": "Product", "client_step": "Client step", "named_answerer": "Named answerer",
    "demo_team": "Demo team", "to_assign": "To assign", "host_to_name": "Host to name", "marketing_agent": "Marketing agent",
}

REPORT_SECTIONS = {"verdict": "Verdict and when it was last reviewed", "owners": "Done, due and overdue by owner", "waiting": "Items waiting for approval", "escalations": "Escalations (overdue more than 7 days)"}
ESCALATE_AFTER_DAYS = 7
