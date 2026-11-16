"""Website forms into the CRM: the Framer webhook, its mapping table, raw captures and three OFF switches (M1, 16 Nov 2026).

Revision ID: 572
Revises: 571
Create Date: 2026-11-16

website_webhook (one row): the sealed signing secret (and the one before it for 24 hours after a change). website_forms: which form key is which lead type,
channel and side. website_captures: every signed delivery as it came, written before anything else so a lead is never lost. Three lead_automation switches,
all OFF: website_webhook_on, arrival_alert_on, bridge_on. The number is a placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "572"
down_revision = "571"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for name in ("website_webhook_on", "arrival_alert_on", "bridge_on"):
        op.add_column("lead_automation", sa.Column(name, sa.Boolean, nullable=False, server_default=sa.false()))
    op.add_column("lead_automation", sa.Column("bridge_since", sa.DateTime(timezone=True)))
    op.create_table(
        "website_webhook",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("secret", sa.Text),
        sa.Column("secret_hint", sa.String(8)),
        sa.Column("previous_secret", sa.Text),
        sa.Column("previous_until", sa.DateTime(timezone=True)),
        sa.Column("updated_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("last_delivery_at", sa.DateTime(timezone=True)),
    )
    op.create_table(
        "website_forms",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("workspace", sa.Text, nullable=False, server_default="sales"),
        sa.Column("form_key", sa.String(80), nullable=False, unique=True),
        sa.Column("label", sa.String(200), nullable=False),
        sa.Column("lead_type", sa.String(24), nullable=False),
        sa.Column("channel", sa.String(160)),
        sa.Column("side", sa.String(16), nullable=False, server_default="sales"),
        sa.Column("active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "website_captures",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("workspace", sa.Text, nullable=False, server_default="sales"),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("form_key", sa.String(80), nullable=False),
        sa.Column("submission_id", sa.String(200)),
        sa.Column("body", sa.Text, nullable=False),
        sa.Column("ip", sa.String(64)),
        sa.Column("lead_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("inbound_leads.id", ondelete="SET NULL")),
        sa.Column("outcome", sa.String(24), nullable=False, server_default="received"),
        sa.Column("error", sa.Text),
    )
    op.create_index("ix_website_captures_form_sub", "website_captures", ["form_key", "submission_id"])
    op.create_index("ix_website_captures_received", "website_captures", ["received_at"])


def downgrade() -> None:
    op.drop_table("website_captures")
    op.drop_table("website_forms")
    op.drop_table("website_webhook")
    for name in ("bridge_since", "bridge_on", "arrival_alert_on", "website_webhook_on"):
        op.drop_column("lead_automation", name)
