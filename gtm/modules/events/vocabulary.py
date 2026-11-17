"""The words the event foundation uses, and the default checklist (generic: no event's own data lives in code)."""
from __future__ import annotations

from typing import Any

TYPES = ("tradeshow", "roundtable", "webinar")
STATUSES = ("Proposed", "Qualified", "Quoted", "Approved", "Confirmed", "Done")
CONFIRMED = "Confirmed"
# A suggestion list for the optional ``format`` label on an event (a roundtable may be a fireside chat or a dinner). The label never changes the type or its template.
FORMAT_SUGGESTIONS = ("Roundtable", "Fireside chat", "Dinner")
# Types that run a booth, ship materials and send travellers. The others (roundtable, webinar) have their own checklist template and no booth, shipment, goodie or travel work.
BOOTH_TYPES = frozenset({"tradeshow"})
# Stage names stay the CRM's. A type's label is shown only where the name misleads for it (an own event is costed, not quoted by an organiser).
STAGE_LABELS: dict[str, dict[str, str]] = {"roundtable": {"Quoted": "Costed"}, "webinar": {"Quoted": "Costed"}}


def stage_labels(event_type: str) -> dict[str, str]:
    return {stage: STAGE_LABELS.get(event_type, {}).get(stage, stage) for stage in STATUSES}
DOC_KINDS = ("quote", "agreement", "insurance", "manual", "floorplan", "order")
APPROVAL_KINDS = ("qualification", "commercial", "finance", "expense")
GATE_KINDS = ("qualification", "commercial", "finance")
DECISIONS = ("approve", "reject", "more_info", "go", "go_with_changes", "no_go")
POSITIVE = frozenset({"approve", "go", "go_with_changes"})
NEGATIVE = frozenset({"reject", "no_go"})
NEEDS_REASON = frozenset({"reject", "no_go", "more_info", "go_with_changes"})
# not_needed: the way to take a row off a checklist (there is no delete). It is closed like done: it counts as done, needs nothing from anyone, and closes its task.
ITEM_STATUSES = ("pending", "done", "covered_by_package", "to_buy", "to_ship", "not_needed")
CLOSED_ITEM = frozenset({"done", "covered_by_package", "not_needed"})
# A marketing member's function, which routes a checklist item's task (owner_function).
FUNCTIONS = ("events", "content", "seo_aeo", "demand_gen", "abm")
PAYABLE_STATUSES = ("pending", "sent", "paid", "failed")
APPROVAL_MODES = ("sequence", "all")
COMMENT = "comment"  # a note on an approval: never a yes or a no, never changes its status
# What a request's history lines are called. "decision" and "comment" also come from event_approval_decisions (phase 1), merged in when the page reads.
ACTIVITY_KINDS = ("note", "comment", "document", "change", "decision", "ask", "email", "reset", "email_reply")
# approval_email_reply_capture_enabled: capture emailed replies to those emails as notes (off; works only while approval_email_enabled is on too).
# approval_email_enabled: the one switch for emailing approvers about a request (off). approval_email_cc: user ids copied on those emails (empty).
# How an event lead can end (Events E3). The list is admin-editable (``lead_end_statuses`` in the events settings); this is its default. CONVERTED is always in the list: only "Convert to deal" sets it.
CONVERTED = "converted to deal"
LEAD_END_STATUSES = (CONVERTED, "not interested", "no response", "closed")
# The event fit check's verdict thresholds (editable in Settings > Events; the CEO approved these defaults 17 Nov): GO needs at least go_icp ICP accounts with the right persona AND go_tier1 Tier 1 or active-deal
# accounts (and cost per meeting within the limit, when one is set); GO SMALL needs small_icp AND small_tier1; anything less is SKIP. The cost limit is the separate ``cost_per_meeting_limit``.
FIT_THRESHOLDS = ("fit_go_icp", "fit_go_tier1", "fit_small_icp", "fit_small_tier1")
SETTINGS_DEFAULTS: dict[str, Any] = {"lead_end_statuses": list(LEAD_END_STATUSES), "approval_chain": {}, "approval_mode": {}, "tasks_enabled": False, "approval_email_enabled": False, "approval_email_cc": [], "approval_email_reply_capture_enabled": False, "cost_per_meeting_limit": None, "fit_go_icp": 15, "fit_go_tier1": 3, "fit_small_icp": 8, "fit_small_tier1": 1, "post_review_reviewers": []}


def rank(status: str) -> int:
    return STATUSES.index(status)


def _item(stage: str, key: str, label: str, group: str, offset: int | None, *, required: bool = False, function: str | None = "events", kind: str = "marketing") -> dict[str, Any]:
    return {"stage": stage, "key": key, "label": label, "group": group, "offset_days": offset, "owner_function": function, "required": required, "owner_kind": kind}


_C = "Contract review"
# Used when Settings holds no template rows for the event's type. The contract questions finance raises on a quote or order form are
# required before the event can leave the Quoted stage.
DEFAULT_TEMPLATE: list[dict[str, Any]] = [
    _item("Proposed", "fit_summary", "Read the fit summary: which of our accounts attend, and the right people", "Decision", None),
    _item("Proposed", "expected_cost", "Record the expected cost and the booth options on offer", "Decision", None, required=True),
    _item("Qualified", "quote_requested", "Get the quote or order form from the organiser and attach it", "Quote", None, required=True),
    _item("Quoted", "contract_signatory", "Who signs: is Beacon a signatory, or do the venue and organiser sign?", _C, None, required=True),
    _item("Quoted", "contract_payment_routing", "Payment routing: who is paid, by whom, and through which party", _C, None, required=True, function="finance"),
    _item("Quoted", "contract_cost_caps", "Time-and-materials and crew costs have a cap in the agreement", _C, None, required=True),
    _item("Quoted", "contract_exclusions", "Items the price leaves out are listed and budgeted (for example electricity)", _C, None, required=True),
    _item("Quoted", "contract_vat", "VAT: is it recoverable for the US entity, and is it counted in the budget?", _C, None, required=True, function="finance"),
    _item("Approved", "agreement_signed", "Agreement e-signed by the approver and attached to the event", "Agreement", None, required=True),
    _item("Confirmed", "travellers", "Name who is going and book their travel", "Travel", 30),
    _item("Confirmed", "booth_plan", "Booth and AV: what the package covers, what to buy, what to ship", "Booth", 30),
    _item("Confirmed", "shipping", "Ship materials before the organiser's deadline", "Booth", 14),
    _item("Confirmed", "artwork_to_supplier", "Submit the artwork to the organiser's supplier (booth backdrop, screens)", "Booth", 21),
    _item("Confirmed", "screen_content", "Prepare the content for the booth screens", "Booth", 21),
    _item("Confirmed", "shipping_cutoff", "Shipping cut-off date from the organiser: confirm and record it", "Booth", 21),
    _item("Confirmed", "keynote_details", "Send keynote and speaker details to the organiser", "Speaking", 30),
    _item("Confirmed", "pass_registration", "Register the passes and attendee names", "Travel", 21),
    _item("Confirmed", "visa_travel_docs", "Check visas and travel documents for travellers", "Travel", 45),
    _item("Confirmed", "gifts", "Gifts and handouts ordered", "Booth", 14),
    _item("Confirmed", "meetings_booked", "Meetings booked with the accounts attending", "Meetings", 10, kind="sales"),
    _item("Done", "debrief", "Hold the debrief and record the leads", "After", -2),
    _item("Done", "review", "Review the cost against the results", "After", -14),
]
