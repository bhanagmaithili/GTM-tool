"""Prospect activity log: who added/changed/deleted a prospect, and when.

Also backfills one "Added" entry per existing prospect from what the CRM already
knows (created time, and the uploader where it was recorded).

Revision ID: 154
Revises: 153
Create Date: 2026-10-28
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "154"
down_revision = "153"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "contact_audit_log",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("contact_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("contact_name", sa.String(), nullable=True),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("actor_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("actor_name", sa.String(), nullable=True),
        sa.Column("action", sa.String(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("changes", postgresql.JSONB(), nullable=True),
        sa.Column("via", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_contact_audit_log_contact_id", "contact_audit_log", ["contact_id", "created_at"])
    op.create_index("ix_contact_audit_log_company_id", "contact_audit_log", ["company_id"])
    op.create_index("ix_contact_audit_log_actor_id", "contact_audit_log", ["actor_id"])
    op.create_index("ix_contact_audit_log_action", "contact_audit_log", ["action"])
    op.create_index("ix_contact_audit_log_created_at", "contact_audit_log", ["created_at"])

    # One "Added" row per existing prospect. Who added it, best source first:
    #   1. the manual form / CSV upload stamped the uploader in enrichment_data,
    #   2. else the sourcing batch (file) the prospect's account came in with,
    #   3. else unknown.
    op.execute(
        """
        INSERT INTO contact_audit_log
            (id, contact_id, contact_name, company_id, actor_id, actor_name, action, summary, via, created_at)
        SELECT gen_random_uuid(), c.id,
               NULLIF(btrim(coalesce(c.first_name, '') || ' ' || coalesce(c.last_name, '')), ''),
               c.company_id,
               u.id,
               coalesce(u.name, c.enrichment_data->>'uploaded_by', b.created_by_name),
               'added',
               CASE
                 WHEN u.id IS NOT NULL OR c.enrichment_data->>'uploaded_by' IS NOT NULL
                   THEN 'Added by ' || coalesce(u.name, c.enrichment_data->>'uploaded_by')
                 WHEN b.created_by_name IS NOT NULL
                   THEN 'Added by ' || b.created_by_name || ' (uploaded the batch file'
                        || CASE WHEN b.filename IS NOT NULL THEN ' "' || b.filename || '"' ELSE '' END
                        || ' this account came in with)'
                 ELSE 'Added (before the activity log started; who added it was not recorded)'
               END,
               'backfill', c.created_at
        FROM contacts c
        LEFT JOIN users u ON lower(u.email) = lower(c.enrichment_data->>'uploaded_by')
        LEFT JOIN companies co ON co.id = c.company_id
        LEFT JOIN sourcing_batches b ON b.id = co.sourcing_batch_id
        """
    )


def downgrade() -> None:
    op.drop_table("contact_audit_log")
