"""What each kind of alert is: something to act on or news, and how urgent. Unknown kinds are news."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Box = Literal["action", "updates"]
Priority = Literal["urgent", "normal", "fyi"]


@dataclass(frozen=True)
class Kind:
    label: str
    box: Box
    priority: Priority = "normal"


KINDS: dict[str, Kind] = {
    # Something to do.
    "marketing_assignment_untouched": Kind("Lead not picked up", "action", "urgent"),
    "lead_pickup_overdue": Kind("Lead not picked up", "action", "urgent"),
    "prospect_followup_due": Kind("Follow-up due", "action"),
    "next_step_due": Kind("Next step due", "action"),
    "deal_no_next_step": Kind("No next step", "action"),
    "no_next_steps": Kind("No next step", "action"),
    "missing_close_date": Kind("No close date", "action"),
    "meeting_booked_suggest_deal": Kind("Create the deal?", "action"),
    "qualified_lead": Kind("Qualified lead", "action"),
    "at_risk": Kind("Deal at risk", "action", "urgent"),
    "stale_deal": Kind("Deal gone quiet", "action"),
    "cooling_sequence": Kind("Sequence cooling", "action"),
    "no_pre_brief": Kind("Meeting without prep", "action"),
    "research_blocker": Kind("Research blocked", "action"),
    "hot_prospect": Kind("Hot prospect", "action", "urgent"),
    "reply_received": Kind("Reply", "action", "urgent"),
    "first_meeting_unmarked": Kind("Mark a first meeting", "action", "urgent"),
    "meeting_follow_up_missing": Kind("Update the deal", "action"),
    "deal_review_due": Kind("Deal review", "action"),
    "pipeline_coverage_low": Kind("Pipeline coverage", "action"),
    "sdr_behind_pace": Kind("Behind pace", "action"),
    "plan_watch": Kind("Plan watch", "action"),
    # News.
    "plan_milestone": Kind("Milestone", "updates", "fyi"),
    "records_added": Kind("Records added", "updates", "fyi"),
    "email_opened": Kind("Email opened", "updates", "fyi"),
    "email_link_clicked": Kind("Link clicked", "updates", "fyi"),
    "demo_scheduled": Kind("Demo booked", "updates"),
    "demo_done": Kind("Demo held", "updates"),
    "demo_rescheduled": Kind("Demo moved", "updates"),
}
NEWS = Kind("Update", "updates", "fyi")


def kind_of(kind: str) -> Kind:
    return KINDS.get(kind, NEWS)


def kinds_in(box: Box) -> list[str]:
    return [key for key, k in KINDS.items() if k.box == box]
