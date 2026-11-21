"""The tables the sourcing-to-won views read; the modules that own them write them."""
from __future__ import annotations

from sqlalchemy import Boolean, Integer, Numeric, String, Text, column, table
from sqlalchemy.dialects.postgresql import JSONB, UUID
from gtm.modules.analytics import workspace_tables as ws
from gtm.platform import workspace

accounts = ws.table("companies",
    column("id", UUID), column("name", String), column("domain", String), column("region", String), column("assigned_to_id", UUID),
    column("sdr_id", UUID), column("account_status", String), column("created_at"), column("sdr_assigned_at"), column("prospected_at"),
    column("deleted_at"), column("merged_into_id", UUID),
)  # fmt: skip
people = ws.table("contacts",
    column("id", UUID), column("company_id", UUID), column("email", String), column("phone", String), column("linkedin_url", String),
    column("title", String), column("buying_role", String), column("do_not_contact", Boolean), column("cooldown_until"),
    column("prospect_status", String), column("prospected_at"), column("email_status", String), column("touch_count", Integer),
    column("last_touched_at"), column("history_outcome", String), column("sdr_id", UUID), column("assigned_to_id", UUID),
)  # fmt: skip
touches = ws.table("activities",
    column("id", UUID), column("type", String), column("medium", String), column("source", String), column("external_source", String),
    column("contact_id", UUID), column("deal_id", UUID), column("created_by_id", UUID), column("content", Text), column("created_at"),
    column("metadata", JSONB),
)  # fmt: skip
sourcing = ws.table("sourcing_accounts",
    column("section", String), column("motion", String), column("status", String), column("is_test", Boolean), column("verdict", String),
    column("source_id", String), column("exa_fallback", Boolean), column("created_at"),
)  # fmt: skip
runs = ws.table("studio_run_log", column("section", String), column("job_slot", String), column("status", String), column("is_test", Boolean), column("queued_at"), column("usage", JSONB))
account_plan = table("migration_account_plan", column("status", String))
batches = table("sourcing_batches", column("status", String), column("total_rows", Integer), column("created_companies", Integer), column("created_at"))
watch = table("intent_watch", column("segment", String), column("last_checked_at"))
alerts = table("intent_alerts", column("kind", String), column("status", String), column("silent", Boolean), column("domain", String))
enrollments = ws.table("enrollments",
    column("id", UUID), column("sequence_id", UUID), column("contact_id", UUID), column("sender_id", UUID), column("status", String),
    column("replied_at"), column("reply_tone", String), column("stop_reason", String), column("workspace", String),
)  # fmt: skip
step_runs = ws.table("sequence_step_runs", column("enrollment_id", UUID), column("kind", String), column("status", String), column("outcome", String), column("bounced_at"))
drafts = ws.table("outreach_draft", column("enrollment_id", UUID), column("contact_id", UUID), column("channel", String), column("subject", String), column("status", String), column("sent_at"), column("bounced_at"), column("workspace", String))
sequences = ws.table("sequences", column("id", UUID), column("name", String), column("reviewed", Boolean), column("workspace", String))
inboxes = table("outreach_inbox", column("id", UUID))
link = table("contact_linkedin_link", column("contact_id", UUID), column("user_id", UUID), column("status", String))
linkedin_events = table("linkedin_send_event", column("rep_user_id", UUID), column("contact_id", UUID), column("type", String))
tasks = ws.table("tasks", column("assigned_to_id", UUID), column("status", String), column("due_at"), column("workspace", String))
users = table("users", column("id", UUID), column("name", String), column("email", String), column("role", String), column("is_active", Boolean))
plan_people = table("sales_plan_people", column("user_id", UUID), column("plan_role", String), column("active", Boolean))
meetings = table(
    "meetings",
    column("id", UUID), column("deal_id", UUID), column("company_id", UUID), column("owner_user_id", UUID), column("scheduled_at"), column("title", String), column("meeting_type", String),
    column("created_at"), column("status", String), column("external_source", String), column("attendees", JSONB), column("is_internal", Boolean), column("workspace", String),
)  # fmt: skip
qualifications = table("meeting_qualifications", column("id", UUID))
cycle_state = table("deal_cycle_state", column("deal_id", UUID), column("momentum", String))
open_deals = workspace.table(
    "deals",
    column("id", UUID), column("company_id", UUID), column("stage", String), column("value", Numeric), column("assigned_to_id", UUID),
    column("pipeline_type", String), column("deleted_at"), column("name", String), column("first_year_acv", Numeric),
)  # fmt: skip
