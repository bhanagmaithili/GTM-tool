"""Content sequences S2 follow-up: the Marketing Content Pipeline slot is a workflow slot, started through its webhook like marketing.qualify.

Revision ID: 672
Revises: 671
Create Date: 2026-11-16

Studio could not confirm that a workflow with no trigger can be started by its id, so the slot becomes kind "workflow" (the sealed webhook address is pasted by an admin in Settings,
Agents & Workflows, once Studio has made the trigger). It stays OFF; a slot that already has a webhook is left alone. The number is a placeholder until Build renumbers it.
"""
import sqlalchemy as sa
from alembic import op

revision = "672"
down_revision = "671"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.get_bind().execute(sa.text("UPDATE studio_job_slots SET kind = 'workflow', enabled = false WHERE key = 'marketing.content_pipeline' AND webhook_sealed IS NULL AND kind = 'agent'"))


def downgrade() -> None:
    op.get_bind().execute(sa.text("UPDATE studio_job_slots SET kind = 'agent' WHERE key = 'marketing.content_pipeline' AND webhook_sealed IS NULL"))
