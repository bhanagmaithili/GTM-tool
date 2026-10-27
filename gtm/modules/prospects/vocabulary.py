"""Prospect picklists (defaults the workspace can change) and the list hygiene rules.

The values match the legacy app, which still validates some of them on write,
so a workspace can relabel, recolour, reorder and re-flag these options, while
new values wait until their writes move to /api/v2.
"""
from __future__ import annotations

from gtm.platform.picklists import PicklistOption as O
from gtm.platform.picklists import register

ENTITY = "prospect"

STATUSES = register(ENTITY, "status", [
    O(value="cold", label="Cold"),
    O(value="in_progress", label="In Progress", color="blue"),
    O(value="meeting_booked", label="Meeting Booked", color="purple", flags={"updates_account": True}),
    O(value="meeting_done", label="Meeting Done", color="teal", flags={"updates_account": True}),
    O(value="in_pipeline", label="In Pipeline", color="green"),
    O(value="not_the_right_prospect", label="Not the Right Prospect", color="red", flags={"requires_reason": True}),
    O(value="dnd", label="DND", color="red", hint="Do not disturb", flags={"requires_reason": True}),
    O(value="reach_out_later", label="Reach Out Later", color="amber", flags={"requires_reason": True}),
    O(value="not_interested", label="Not interested"),
])  # fmt: skip

PERSONAS = register(ENTITY, "persona", [
    O(value="economic_buyer", label="Economic Buyer", color="purple", hint="Signs off on budget"),
    O(value="champion", label="Champion", color="green", hint="Owns the problem and pushes for a fix"),
    O(value="technical_evaluator", label="Tech Evaluator", color="blue", hint="Judges fit and integration"),
    O(value="unknown", label="Unknown"),
])  # fmt: skip

SEQUENCE_STATUSES = register(ENTITY, "sequence_status", [
    O(value="research_needed", label="Research Needed"),
    O(value="ready", label="Ready", color="blue"),
    O(value="queued_instantly", label="Queued — Instantly", color="amber"),
    O(value="sent", label="Sent", color="amber"),
    O(value="replied", label="Replied", color="green"),
    O(value="meeting_booked", label="Meeting Booked", color="purple"),
])  # fmt: skip

# Colours follow the call progress dots: green booked, blue warm, red closed, amber attempted.
CALL_OUTCOMES = register(ENTITY, "call_disposition", [
    O(value="demo_scheduled_booked", label="Demo Scheduled/Booked", color="green", flags={"positive": True}),
    O(value="meeting_confirmed", label="Meeting Confirmed", color="green", flags={"positive": True}),
    O(value="interested_follow_up_required", label="Interested/Follow-up Required", color="blue", flags={"follow_up": True}),
    O(value="call_back_later_rescheduled", label="Call Back Later/Rescheduled", color="blue", flags={"follow_up": True}),
    O(value="referral", label="Referral", color="amber"),
    O(value="no_answer_busy_signal", label="No Answer/Busy Signal", color="amber"),
    O(value="hang_up", label="Hung-up", color="amber"),
    O(value="redirected_other_icp", label="Redirected to other ICP", color="amber"),
    O(value="gatekeeper_connected_to_admin", label="Gatekeeper (connected to admin, not lead)", color="red"),
    O(value="connected_not_interested", label="Connected - Not Interested", color="red"),
    O(value="contact_poor_fit", label="Contact Poor Fit", color="red"),
    O(value="invalid_number_wrong_number", label="Invalid Number/Wrong Number", color="red"),
    O(value="do_not_contact_dnc", label="Do Not Contact/DNC", color="red"),
])  # fmt: skip

LINKEDIN_STATUSES = register(ENTITY, "linkedin_status", [
    O(value="sent", label="Sent", color="amber"),
    O(value="inmail", label="In mail", color="amber"),
    O(value="accepted", label="Accepted", color="blue"),
    O(value="follow_up", label="Follow-up", color="blue"),
    O(value="meeting_booked", label="Meeting booked", color="green"),
    O(value="meeting_rejected", label="Meeting rejected", color="red"),
])  # fmt: skip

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
