"""Lead automation: marketing sequence rules and the switches (M1 lead flow, 15 Nov 2026).

Revision ID: 529
Revises: 528
Create Date: 2026-11-15

Two OFF switches on lead_automation (sequence_on, unassigned_notice_on) and the lead_sequence_rules table, empty: the first active rule, in position
order, that matches a lead picks its sequence. Nothing changes until an admin adds rules and switches it on. No What's new row: nothing visible
changes until then (the number is a placeholder until Build renumbers it onto its train).
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "529"
down_revision = "528"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("lead_automation", sa.Column("sequence_on", sa.Boolean, nullable=False, server_default=sa.false()))
    op.add_column("lead_automation", sa.Column("unassigned_notice_on", sa.Boolean, nullable=False, server_default=sa.false()))
    op.create_table(
        "lead_sequence_rules",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("position", sa.Integer, nullable=False, server_default="0"),
        sa.Column("name", sa.Text, nullable=False, server_default=""),
        sa.Column("active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("workspace", sa.Text),
        sa.Column("motion", sa.Text),
        sa.Column("lead_type", sa.Text),
        sa.Column("key_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("integration_keys.id", ondelete="SET NULL")),
        sa.Column("channel_prefix", sa.Text),
        sa.Column("form_contains", sa.Text),
        sa.Column("sequence_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("sequences.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_lead_sequence_rules_position", "lead_sequence_rules", ["position"])


def downgrade() -> None:
    op.drop_index("ix_lead_sequence_rules_position", table_name="lead_sequence_rules")
    op.drop_table("lead_sequence_rules")
    op.drop_column("lead_automation", "unassigned_notice_on")
    op.drop_column("lead_automation", "sequence_on")
