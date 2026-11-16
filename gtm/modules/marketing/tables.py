"""The tables marketing reads; accounts, prospects, deals and the activity log write them."""
from __future__ import annotations

from sqlalchemy import Boolean, Numeric, String, column, table
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from gtm.platform import workspace

companies = table(
    "companies",
    column("id", UUID), column("name", String), column("lead_origin", String), column("marketing_channel", String),
    column("marketing_added_at"), column("created_at"), column("deleted_at"), column("sdr_id", UUID),
    column("assigned_to_id", UUID), column("events", ARRAY(String)),
    # A shared account: a regular account that is also in Marketing Inbound, with its own marketing AE and SDR.
    column("marketing_shared_at"), column("marketing_ae_id", UUID), column("marketing_sdr_id", UUID),
    # First-touch UTM fields and campaign/asset, as the lead came in (null until a sender sends them).
    column("marketing_attribution", JSONB),
)  # fmt: skip
contacts = table("contacts", column("id", UUID), column("company_id", UUID), column("lead_origin", String), column("marketing_added_at"), column("created_at"))
deal_contacts = table("deal_contacts", column("deal_id", UUID), column("contact_id", UUID))
deals = workspace.table(
    "deals",
    column("id", UUID), column("company_id", UUID), column("name", String), column("value", Numeric), column("currency_code", String),
    column("close_date_est"), column("meeting_booked_with", String), column("pipeline_type", String),
    column("is_marketing_lead", Boolean), column("assigned_to_id", UUID), column("deleted_at"), column("marketing_attribution", JSONB),
)  # fmt: skip
activities = table("activities", column("type", String), column("contact_id", UUID), column("deal_id", UUID), column("created_at"))
milestones = table("company_stage_milestones", column("company_id", UUID), column("deal_id", UUID), column("milestone_key", String), column("first_reached_at"))
# One row per AE/SDR assignment of a marketing account (app/services/marketing_assignment_tracking.py).
reminders = table("marketing_assignment_reminders", column("company_id", UUID), column("assigned_at"), column("status", String))
# One row per meeting (app.models.meeting). Carried by workspace, so a read filters it by hand.
meetings = table(
    "meetings", column("id", UUID), column("company_id", UUID), column("scheduled_at"), column("status", String), column("is_internal", Boolean), column("workspace", String)
)
# The marketing asset record (migration 575): only what the dashboard labels rows with.
assets = table("marketing_assets", column("id", UUID), column("asset_key", String), column("title", String))
