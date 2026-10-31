"""Rakesh's decisions on the deal cycle and M3 (2026-10-31): real meeting times, a watch that only runs when something's due, approvers in order, and tighter stop lines.

Revision ID: 204
Revises: 203
"""
from __future__ import annotations

import json

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "204"
down_revision = "203"
branch_labels = None
depends_on = None

RAKESH = "rakesh@beacon.li"
WORKFLOW_ID = "6ae5a3ec8efcc0459a710fdf"
AGENT_ID = "6ae5a3cc5326a7cb6afb93a1"
# The list Rakesh approved. Annie edits from here. Never ISO 42001.
APPROVED_FACTS = (
    ("security_compliance", "SOC 2 Type II"), ("security_compliance", "ISO 27001"), ("security_compliance", "GDPR"), ("security_compliance", "CCPA"), ("security_compliance", "VAPT every six months"), ("security_compliance", "Cyber insurance"),
    ("deployment", "Customer-cloud deployment"), ("data_ai_handling", "PII redaction"), ("data_ai_handling", "Configurable zero retention"), ("data_ai_handling", "Bring your own model"), ("data_ai_handling", "Customer data is never shared"),
)
SEED_NOTE = "The approved list, from Rakesh."


def upgrade() -> None:
    op.add_column("meetings", sa.Column("ends_at", sa.DateTime(), nullable=True))
    op.add_column("meetings", sa.Column("time_zone", sa.String(64), nullable=True))
    op.add_column("deal_cycle_state", sa.Column("watched_key", sa.Text(), nullable=True))
    op.add_column("deal_cycle_state", sa.Column("attendees", JSONB(), nullable=False, server_default="[]"))
    op.add_column("deal_cycle_state", sa.Column("loss_review_detail", JSONB(), nullable=True))
    op.add_column("deal_cycle_state", sa.Column("folder_shared_at", sa.DateTime(), nullable=True))
    op.add_column("deal_cycle_state", sa.Column("moved_brief_at", sa.DateTime(), nullable=True))
    for table in ("deal_cycle_drafts", "deal_cycle_documents"):
        op.add_column(table, sa.Column("pricing_first_by_id", UUID(as_uuid=True), nullable=True))
        op.add_column(table, sa.Column("pricing_first_at", sa.DateTime(), nullable=True))
    op.add_column("deal_cycle_settings", sa.Column("document_editors", JSONB(), nullable=False, server_default="[]"))
    op.add_column("migration_settings", sa.Column("merge_stop_cross_domain", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.alter_column("migration_settings", "merge_stop_percent", server_default="25")
    op.alter_column("migration_settings", "merge_stop_group", server_default="5")
    connection = op.get_bind()
    connection.execute(sa.text("UPDATE migration_settings SET merge_stop_percent = 25 WHERE merge_stop_percent = 30"))
    connection.execute(sa.text("UPDATE migration_settings SET merge_stop_group = 5 WHERE merge_stop_group = 25"))
    connection.execute(sa.text("UPDATE studio_job_slots SET studio_id = :id WHERE key = 'deal_cycle' AND studio_id IS NULL"), {"id": WORKFLOW_ID})
    connection.execute(sa.text("UPDATE studio_job_slots SET studio_id = :id WHERE key = 'deal_cycle.single' AND studio_id IS NULL"), {"id": AGENT_ID})
    facts = [{"category": category, "claim": claim, "source": None} for category, claim in APPROVED_FACTS]
    connection.execute(sa.text("UPDATE beacon_facts_versions SET facts = CAST(:facts AS jsonb), note = :note WHERE version = 1 AND facts = '[]'::jsonb"), {"facts": json.dumps(facts), "note": SEED_NOTE})
    # John looks at pricing first, and Rakesh's is the final word. The seeded addresses are right, and deal files outlive a rep with John and Annie on them.
    john = connection.execute(sa.text("SELECT john_email FROM deal_cycle_settings WHERE id = 1")).scalar()
    annie = connection.execute(sa.text("SELECT email FROM users WHERE is_active AND (lower(email) = 'annie@beacon.li' OR lower(name) LIKE 'annie%') ORDER BY email LIMIT 1")).scalar()
    connection.execute(
        sa.text("UPDATE deal_cycle_settings SET pricing_approvers = CAST(:approvers AS jsonb), document_editors = CAST(:editors AS jsonb) WHERE id = 1"),
        {"approvers": json.dumps([email for email in (john, RAKESH) if email]), "editors": json.dumps([email for email in (john, annie) if email])},
    )


def downgrade() -> None:
    connection = op.get_bind()
    connection.execute(sa.text("UPDATE beacon_facts_versions SET facts = '[]'::jsonb, note = 'How it started' WHERE version = 1 AND note = :note"), {"note": SEED_NOTE})
    connection.execute(sa.text("UPDATE studio_job_slots SET studio_id = NULL WHERE key = 'deal_cycle' AND studio_id = :id"), {"id": WORKFLOW_ID})
    connection.execute(sa.text("UPDATE studio_job_slots SET studio_id = NULL WHERE key = 'deal_cycle.single' AND studio_id = :id"), {"id": AGENT_ID})
    connection.execute(sa.text("UPDATE migration_settings SET merge_stop_percent = 30 WHERE merge_stop_percent = 25"))
    connection.execute(sa.text("UPDATE migration_settings SET merge_stop_group = 25 WHERE merge_stop_group = 5"))
    op.alter_column("migration_settings", "merge_stop_group", server_default="25")
    op.alter_column("migration_settings", "merge_stop_percent", server_default="30")
    op.drop_column("migration_settings", "merge_stop_cross_domain")
    op.drop_column("deal_cycle_settings", "document_editors")
    for table in ("deal_cycle_documents", "deal_cycle_drafts"):
        op.drop_column(table, "pricing_first_at")
        op.drop_column(table, "pricing_first_by_id")
    op.drop_column("deal_cycle_state", "moved_brief_at")
    op.drop_column("deal_cycle_state", "folder_shared_at")
    op.drop_column("deal_cycle_state", "loss_review_detail")
    op.drop_column("deal_cycle_state", "attendees")
    op.drop_column("deal_cycle_state", "watched_key")
    op.drop_column("meetings", "time_zone")
    op.drop_column("meetings", "ends_at")
