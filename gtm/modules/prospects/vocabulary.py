"""Prospect picklists (defaults the workspace can change) and the list hygiene rules.

The values match the legacy app, which still validates some of them on write,
so a workspace can relabel, recolour, reorder and re-flag these options, while
new values wait until their writes move to /api/v2.
"""
from __future__ import annotations

from gtm.platform.picklists import PicklistOption as O
from gtm.platform.picklists import FieldMeta, FlagGroup, register

ENTITY = "prospect"

# What a person decides about someone. Everything else is worked out when it's read (lifecycle.py).
DECISION_STATUSES = frozenset({"cold", "not_the_right_prospect", "dnd", "reach_out_later", "not_interested"})
REACH_OUT_LATER = "reach_out_later"
CUSTOMER_STATUS = "customer"
NO_ANSWER = "no_answer_busy_signal"
INVALID_PHONE = "invalid"

STATUSES = register(ENTITY, "status", [
    O(value="cold", label="Cold"),
    O(value="in_progress", label="In Progress", color="blue"),
    O(value="meeting_booked", label="Meeting Booked", color="purple", flags={"updates_account": True}),
    O(value="meeting_done", label="Meeting Done", color="teal", flags={"updates_account": True}),
    O(value="in_pipeline", label="In Pipeline", color="green"),
    O(value="not_the_right_prospect", label="Not the Right Prospect", color="red", flags={"requires_reason": True}),
    O(value="dnd", label="DND", color="red", hint="Do not disturb", flags={"requires_reason": True, "no_calls": True}),
    O(value="reach_out_later", label="Reach Out Later", color="amber", flags={"requires_reason": True}),
    O(value="not_interested", label="Not interested"),
    O(value="customer", label="Customer", color="green"),
], FieldMeta(title="Prospect statuses", description="Where a prospect stands. The CRM's rules still check these values, so they can be renamed, recoloured and reordered but not added to yet.", fixed=True, groups=(FlagGroup("Asks for a reason", {"requires_reason": "A reason is required when someone picks it"}), FlagGroup("Moves the account too", {"updates_account": "Also sets the account to this status"}), FlagGroup("Stops calls", {"no_calls": "The prospect can't be called"}))))  # fmt: skip

PERSONAS = register(ENTITY, "persona", [
    O(value="economic_buyer", label="Economic Buyer", color="purple", hint="Signs off on budget"),
    O(value="champion", label="Champion", color="green", hint="Owns the problem and pushes for a fix"),
    O(value="technical_evaluator", label="Tech Evaluator", color="blue", hint="Judges fit and integration"),
    O(value="unknown", label="Unknown"),
], FieldMeta(title="Personas", description="The buying role a prospect plays. Talking points and objection handles are picked by it.", fixed=True))  # fmt: skip

SEQUENCE_STATUSES = register(ENTITY, "sequence_status", [
    O(value="research_needed", label="Research Needed"),
    O(value="ready", label="Ready", color="blue"),
    O(value="queued_instantly", label="Queued — Instantly", color="amber"),
    O(value="sent", label="Sent", color="amber"),
    O(value="interested", label="Interested", color="blue"),
    O(value="replied", label="Replied", color="green"),
    O(value="no_response", label="No response", color="gray"),
    O(value="meeting_booked", label="Meeting Booked", color="purple"),
    O(value="meeting_completed", label="Meeting Done", color="teal"),
    O(value="not_interested", label="Not Interested", color="red"),
    O(value="unsubscribed", label="Unsubscribed", color="red"),
    O(value="bounced", label="Bounced", color="red"),
    O(value="completed", label="Sequence Done"),
    O(value="closed", label="Closed"),
], FieldMeta(title="Sequence statuses", description="Where a prospect is in their outreach sequence.", fixed=True))  # fmt: skip

# Colours follow the call progress dots: green booked, blue warm, red closed, amber attempted.
# Flags drive the call screen, so a workspace can regroup or re-rule outcomes without code:
#   positive / negative / no_contact  which group the picker shows it in (none of them: "Follow-up");
#   spoke / callback                  the call outcome it suggests (neither: "No answer");
#   follow_up                         a follow-up date is required, and a reminder is created;
#   books_meeting                     a meeting was booked on the call;
#   status_<value>                    the prospect status it sets (a booked meeting is never downgraded,
#                                     and Not interested or DND only move to a booked meeting).
# A wrong number is about the phone, not the person (Rakesh, 4 Nov): it marks only that phone invalid, and no workspace setting
# can make it set a status, so it never makes anyone DND or do not contact.
WRONG_NUMBER = "invalid_number_wrong_number"
STATUS_GROUP = "Sets the prospect's status to"
# What it asks for instead: a task for their rep to find the right number, closed once the number changes.
NEW_NUMBER_ACTION = "find_new_number"


def new_number_key(contact_id: object) -> str:
    return f"new_number:{contact_id}"
CALL_OUTCOMES = register(ENTITY, "call_disposition", [
    O(value="demo_scheduled_booked", label="Demo Scheduled/Booked", color="green", hint="They agreed to a demo; the deal suggestion follows",
      flags={"status_meeting_booked": True, "positive": True, "spoke": True, "books_meeting": True}),
    O(value="interested_follow_up_required", label="Interested/Follow-up Required", color="blue", hint="Warm, but needs another touch",
      flags={"status_in_progress": True, "positive": True, "spoke": True, "follow_up": True}),
    O(value="meeting_confirmed", label="Meeting Confirmed", color="green", hint="They confirmed a meeting that was already booked",
      flags={"status_meeting_booked": True, "positive": True, "spoke": True, "books_meeting": True}),
    O(value="call_back_later_rescheduled", label="Call Back Later/Rescheduled", color="blue", hint="They asked you to call at another time",
      flags={"status_reach_out_later": True, "callback": True, "follow_up": True}),
    O(value="gatekeeper_connected_to_admin", label="Gatekeeper (connected to admin, not lead)", color="red",
      hint="You reached an assistant or admin, not the prospect", flags={"status_reach_out_later": True, "spoke": True}),
    O(value="referral", label="Referral", color="amber", hint="They pointed you to someone else", flags={"status_in_progress": True, "spoke": True}),
    O(value="redirected_other_icp", label="Redirected to other ICP", color="amber", hint="Wrong person, but they named the right one",
      flags={"status_not_the_right_prospect": True, "spoke": True}),
    O(value="connected_not_interested", label="Connected - Not Interested", color="red", hint="Outreach stops for this prospect",
      flags={"status_not_interested": True, "negative": True, "spoke": True}),
    O(value="contact_poor_fit", label="Contact Poor Fit", color="red", hint="Not the right person for us; outreach stops",
      flags={"status_not_the_right_prospect": True, "negative": True, "spoke": True}),
    O(value="do_not_contact_dnc", label="Do Not Contact/DNC", color="red", hint="Blocks all outreach to this person",
      flags={"status_dnd": True, "negative": True, "spoke": True}),
    O(value="no_answer_busy_signal", label="No Answer/Busy Signal", color="amber", hint="Nobody picked up", flags={"no_contact": True}),
    O(value="invalid_number_wrong_number", label="Invalid Number/Wrong Number", color="red", hint="Fix the number before calling again",
      flags={"no_contact": True}),
    O(value="hang_up", label="Hung-up", color="amber", hint="They hung up before you could talk", flags={"no_contact": True}),
], FieldMeta(title="Call dispositions", description="What happened on a call, as the call screen offers it. Each one decides where it's grouped, the call outcome it suggests and the prospect status it sets.", fixed=True, groups=(FlagGroup("Shown under", {"positive": "Positive", "negative": "Negative", "no_contact": "No contact"}, single=True, none="Follow-up"), FlagGroup("Suggests the call outcome", {"spoke": "Connected", "callback": "Callback"}, single=True, none="No answer"), FlagGroup(STATUS_GROUP, {f"status_{o.value}": o.label for o in STATUSES}, single=True, none="Leave it as it is", help="A booked meeting is never downgraded, and Not interested or DND only move to a booked meeting."), FlagGroup("Follow-up", {"follow_up": "Asks for a follow-up date and creates a reminder"}), FlagGroup("Meeting", {"books_meeting": "Counts as a meeting booked on the call"})), closed=((WRONG_NUMBER, STATUS_GROUP),)))  # fmt: skip

LINKEDIN_STATUSES = register(ENTITY, "linkedin_status", [
    O(value="sent", label="Sent", color="amber", hint="You sent a connection request"),
    O(value="inmail", label="In mail", color="amber", hint="You sent a paid InMail; no connection needed"),
    O(value="accepted", label="Accepted", color="blue", hint="They accepted your request; ready to message"),
    O(value="follow_up", label="Follow-up", color="blue", hint="Conversation in flight; you followed up"),
    O(value="meeting_booked", label="Meeting booked", color="green", hint="A meeting is on the calendar from this thread"),
    O(value="meeting_rejected", label="Meeting rejected", color="red", hint="They declined a meeting; treat it as a hard no"),
], FieldMeta(title="LinkedIn statuses", description="Where a LinkedIn conversation stands.", fixed=True))  # fmt: skip

# Filter tokens for "no value", shared with the legacy filters.
UNREVIEWED = "unreviewed"
NOT_CONTACTED = "not_contacted"
EMAIL_STATES = ("has_email", "missing_email", "verified", "unverified")
REASON_MIN_LENGTH = 5

# List hygiene, as legacy app/repositories/contact.py: automated noise is left
# out of the prospects list unless a person added the prospect deliberately.
MANUAL_SOURCES = ("manual_prospect", "prospect_csv_upload")
NOISE_SOURCES = ("clickup_import_placeholder", "personal_email_sync")
ROLE_EMAIL_PATTERNS = (
    "%noreply%@%", "%no-reply%@%", "%donotreply%@%", "%do-not-reply%@%", "mailer-daemon@%", "postmaster@%",
    "notifications@%", "notification@%", "calendar@%", "invite@%", "invites@%", "support@%", "help@%",
    "billing@%", "admin@%", "info@%", "team@%", "updates@%", "alerts@%",
)  # fmt: skip
GENERIC_LAST_NAME_TOKENS = ("contact", "team", "support", "notifications", "notification")
