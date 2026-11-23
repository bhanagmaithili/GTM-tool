"""What each kind of alert is: something to act on or news, and how urgent. Unknown kinds are news.

``KINDS`` is what the CRM sends today, each with what sends it. ``RETIRED`` is what nothing sends any more (most were the
classic home page's insight cards, or events that are activity types, not alerts); they're kept only so rows that carry
them still read right, so nothing should offer them to people as something they'll hear about.
"""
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
    # Something to do. app/services/marketing_assignment_reminders.py: the 24-hour reminder, or the pickup rule once it's on.
    "marketing_assignment_untouched": Kind("Lead not picked up", "action", "urgent"),
    "lead_pickup_overdue": Kind("Lead not picked up", "action", "urgent"),
    "prospect_followup_due": Kind("Follow-up due", "action"),  # app/services/prospect_reminders.py
    "salesnav_calibration": Kind("Calibration to review", "action"),  # app/api/v1/endpoints/salesnav.py
    "event_pre_alert": Kind("Event coming up", "action"),  # app/tasks/sourcing.py
    "next_step_due": Kind("Next step due", "action"),  # app/services/deal_reminders.py
    "account_nudge": Kind("Account for you", "action"),  # gtm/modules/accounts/nudge.py
    # app/services/disposition_effects.py and the Instantly reply webhook.
    "meeting_booked_suggest_deal": Kind("Create the deal?", "action"),
    # The alert rules (gtm/modules/alerts/catalog.py), delivered by app/tasks/alert_rules.py.
    "lead_waiting": Kind("Lead waiting", "action", "urgent"),
    "approval_waiting": Kind("Event approval", "action", "urgent"),
    "checklist_overdue": Kind("Event item overdue", "action"),
    "goodies_shortfall": Kind("Event goodies short", "action"),
    "first_meeting_unmarked": Kind("Mark a first meeting", "action", "urgent"),
    "meeting_follow_up_missing": Kind("Update the deal", "action"),
    "deal_review_due": Kind("Deal review", "action"),
    "pipeline_coverage_low": Kind("Pipeline coverage", "action"),
    "sdr_behind_pace": Kind("Behind pace", "action"),
    "plan_watch": Kind("Plan watch", "action"),
    "team_activity_drop": Kind("Team activity", "action"),
    "event_accounts_unowned": Kind("Event accounts unowned", "action"),
    "event_accounts_review": Kind("Event accounts to review", "action"),
    "event_hot_lead": Kind("Hot event lead", "action"),
    # The "A prospect replied" rule (key reply_received), sent as the reply arrives: app/services/reply_alerts.py.
    "reply_received": Kind("Reply", "action", "urgent"),
    # The deal cycle (gtm/modules/dealcycle/tell.py).
    "deal_brief_ready": Kind("Meeting brief", "action"),
    "deal_cycle_reminder": Kind("Deal reminder", "action"),
    "account_moved_side": Kind("Account left Partnerships", "updates", "fyi"),
    "deal_notes_missing": Kind("Meeting notes missing", "action", "urgent"),
    "deal_pricing_approval": Kind("Pricing to approve", "action", "urgent"),
    "deal_update_asked": Kind("Update asked for", "action", "urgent"),
    "deal_update_answered": Kind("Update answered", "updates"),
    # MEDDPICC (gtm/modules/meddpicc): the morning reminder, a move for the Head of Sales to approve, and the answer. The
    # morning reminder took over from meddpicc_behind, one deal at a time; migration 236 put its open ones away.
    "meddpicc_behind": Kind("Update MEDDPICC", "action"),
    "meddpicc_pending": Kind("MEDDPICC pending", "action"),
    "meddpicc_request": Kind("Move to approve", "action", "urgent"),
    "reference_request": Kind("Reference request", "action"),  # gtm/modules/advocacy/reference.py: a colleague wants to use your customer as a reference
    "meddpicc_request_answered": Kind("Move answered", "updates"),
    "feedback_received": Kind("Feedback", "action"),  # gtm/modules/feedback/tell.py
    "feedback_needs_you": Kind("Feedback to approve", "action", "urgent"),
    "pause_sent_back": Kind("Pause sent back", "action"),  # gtm/modules/outreach/pause_review.py
    "faq_suggestion": Kind("FAQ suggestions", "action"),  # gtm/modules/faq/notify.py
    # News.
    "plan_milestone": Kind("Milestone", "updates", "fyi"),  # an alert rule
    "records_added": Kind("Records added", "updates", "fyi"),  # app/services/notifications.py, on an add or import
}
# --- Marketing Review & send / My day bell kinds (additive; Marketing workspace only: written with workspace="marketing", so Sales and Partnerships never read them) ---
MARKETING_KINDS: dict[str, Kind] = {
    "piece_to_review": Kind("Piece to approve", "action"),  # "<Piece> is waiting for your approval": its approval step starts (gtm/modules/content)
    "piece_sent_back": Kind("Piece sent back", "action"),  # "Your <piece> was sent back (N changes)"
    "piece_comment": Kind("Comment on your piece", "action"),  # "New comment on <piece>": a reviewer commented, the author is told
    "piece_approved_make_live": Kind("Make it live", "action"),  # "<Piece> is approved, make it live"
    "theme_needed": Kind("Choose the theme", "action"),  # "Choose the theme: <channel>": a sequence run waits for its theme (My day task)
}
KINDS.update(MARKETING_KINDS)
# --- end Marketing block ---
RETIRED: dict[str, Kind] = {
    "deal_no_next_step": Kind("No next step", "action"),
    "no_next_steps": Kind("No next step", "action"),
    "missing_close_date": Kind("No close date", "action"),
    "qualified_lead": Kind("Qualified lead", "action"),
    "at_risk": Kind("Deal at risk", "action", "urgent"),
    "stale_deal": Kind("Deal gone quiet", "action"),
    "cooling_sequence": Kind("Sequence cooling", "action"),
    "no_pre_brief": Kind("Meeting without prep", "action"),
    "research_blocker": Kind("Research blocked", "action"),
    "hot_prospect": Kind("Hot prospect", "action", "urgent"),
    "email_opened": Kind("Email opened", "updates", "fyi"),
    "email_link_clicked": Kind("Link clicked", "updates", "fyi"),
    "demo_scheduled": Kind("Demo booked", "updates"),
    "demo_done": Kind("Demo held", "updates"),
    "demo_rescheduled": Kind("Demo moved", "updates"),
}
# --- R2.1 audit (E1): kinds sent today that were missing from KINDS (they showed as a generic "Update"). Boxes stay as they were
# (Updates), so no count moves; whether any should become Needs action is a product call. Fold into KINDS once merged. ---
AUDITED: dict[str, Kind] = {
    "sourcing_assigned": Kind("New account", "updates", "fyi"),  # app/tasks/sourcing.py: assigned from the Account Backlog or Signals
    "signal_nudge": Kind("Signal to look at", "updates"),  # gtm/modules/watchtower/triage.py: a teammate asks you to look at an account's signal
    "outreach_from_refused": Kind("Alias refused", "updates"),  # gtm/modules/outreach/alias_send.py
    "outreach_inbox_resumed": Kind("Inbox resumed", "updates", "fyi"),  # gtm/modules/outreach/inbox_health.py
    "ownership_health": Kind("Ownership health", "updates"),  # gtm/modules/ownershiphealth/job.py
    "review_action": Kind("Review action", "updates"),  # gtm/modules/salesreview/actions.py (and Marketing's channel review)
    "linkedin_not_found": Kind("Not found on LinkedIn", "updates"),  # gtm/modules/linkedin_send/verify.py
    "watchtower_download": Kind("Watchtower download", "updates"),  # gtm/modules/linkedin_send/card.py
    "meeting_no_ae": Kind("No AE set", "updates"),  # app/tasks/ae_meeting_reminder.py
}
# --- end R2.1 block ---
LABELS: dict[str, Kind] = {**RETIRED, **KINDS, **AUDITED}
# Needs action kinds My day already lists from the records themselves (the follow-up, the deal's next step, the suggested
# deal), so its inbox panel leaves them out rather than show the same work twice. Retired kinds go too: nothing here acts on them.
SHOWN_ON_MY_DAY = frozenset({"prospect_followup_due", "next_step_due", "meeting_booked_suggest_deal", "meddpicc_behind", "meddpicc_pending", *RETIRED})
NEWS = Kind("Update", "updates", "fyi")


def kind_of(kind: str) -> Kind:
    return LABELS.get(kind, NEWS)


def kinds_in(box: Box) -> list[str]:
    """Every kind that lands in the box, retired ones too, so an old row stays where it always was."""
    return [key for key, k in LABELS.items() if k.box == box]
