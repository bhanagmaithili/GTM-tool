"""Inbound leads: one API for website forms, LinkedIn lead forms and event lists, landing in a lead inbox.

- ``integration_keys``: a key per sender (the website form handler, a Zapier or
  Studio bridge for LinkedIn Lead Gen). Only a SHA-256 of each key is kept; the
  key itself is shown once, when an admin creates it.
- ``inbound_leads``: every lead received, as sent (``raw``) and cleaned up, with
  where it came from and what marketing did with it: pending until someone
  accepts it (into an account and a prospect, through the same checks as adding
  one by hand), rejects it, or marks it a duplicate. Test entries from the
  workspace's own domains are kept as ``test``.

Nothing existing changes: no company, prospect or deal is written until a person accepts a lead.

Revision ID: 165
Revises: 164
Create Date: 2026-10-27
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "165"
down_revision = "164"
branch_labels = None
depends_on = None

UUID = postgresql.UUID(as_uuid=True)
STATUSES = "'pending', 'accepted', 'rejected', 'duplicate', 'test'"


def upgrade() -> None:
    op.create_table(
        "integration_keys",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("channel", sa.String(160), nullable=False),
        sa.Column("prefix", sa.String(16), nullable=False),
        sa.Column("key_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("created_by_id", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("last_used_at", sa.DateTime(timezone=True)),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
    )
    op.create_table(
        "inbound_leads",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("channel", sa.String(160)),
        sa.Column("form", sa.String(200)),
        sa.Column("external_id", sa.String(200)),
        sa.Column("email", sa.String(320)),
        sa.Column("first_name", sa.String(120)),
        sa.Column("last_name", sa.String(120)),
        sa.Column("company_name", sa.String(200)),
        sa.Column("domain", sa.String(200)),
        sa.Column("title", sa.String(200)),
        sa.Column("phone", sa.String(60)),
        sa.Column("country", sa.String(80)),
        sa.Column("message", sa.Text()),
        sa.Column("raw", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("reason", sa.Text()),
        sa.Column("account_id", UUID),
        sa.Column("prospect_id", UUID),
        sa.Column("key_id", UUID, sa.ForeignKey("integration_keys.id", ondelete="SET NULL")),
        sa.Column("imported_by_id", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("decided_by_id", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(f"status IN ({STATUSES})", name="inbound_leads_status"),
        sa.CheckConstraint("source IN ('api', 'import')", name="inbound_leads_source"),
    )
    op.create_index("ix_inbound_leads_status_received", "inbound_leads", ["status", sa.text("received_at DESC")])
    op.create_index("ix_inbound_leads_email", "inbound_leads", [sa.text("lower(email)")])
    # A sender's retry of the same submission is the same lead.
    op.create_index("ux_inbound_leads_key_external", "inbound_leads", ["key_id", "external_id"], unique=True, postgresql_where=sa.text("external_id IS NOT NULL"))


def downgrade() -> None:
    op.drop_table("inbound_leads")
    op.drop_table("integration_keys")
