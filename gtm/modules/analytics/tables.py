"""The tables the analytics read; the deals, activity and stage-history code writes them."""
from __future__ import annotations

from sqlalchemy import Boolean, Numeric, String, Text, column, table
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from gtm.platform import workspace

deals = workspace.table(
    "deals",
    column("id", UUID), column("name", String), column("company_id", UUID), column("stage", String), column("value", Numeric),
    column("currency_code", String), column("close_date_est"), column("close_date"), column("created_at"), column("stage_entered_at"),
    column("pipeline_type", String), column("deleted_at"), column("assigned_to_id", UUID), column("sdr_id", UUID),
    column("geography", String), column("source", String), column("is_marketing_lead", Boolean), column("marketing_source", String),
    column("next_step", Text),
)  # fmt: skip
history = table("deal_stage_history", column("deal_id", UUID), column("from_stage", String), column("to_stage", String), column("changed_at"))
companies = table("companies", column("id", UUID), column("name", String), column("lead_origin", String), column("events", ARRAY(String)))
activities = table(
    "activities",
    column("id", UUID), column("type", String), column("deal_id", UUID), column("contact_id", UUID), column("content", Text),
    column("created_at"), column("metadata", JSONB),
)  # fmt: skip
contacts = table("contacts", column("id", UUID), column("company_id", UUID))
settings = table("workspace_settings", column("id"), column("analytics_settings", JSONB))
