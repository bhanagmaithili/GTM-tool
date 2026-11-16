"""Event approvals: a mode column, so a request can wait on all of its approvers in any order (event finance approvals, phase 1).

Revision ID: 559
Revises: 555
Create Date: 2026-11-16

The number is a placeholder until Build renumbers it onto its train. Existing requests keep the default 'sequence' (nothing is backfilled),
so an approval that is already finished, such as an approved finance request, is untouched. Idempotent and reversible.
"""
from alembic import op

revision = "559"
down_revision = "555"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE event_approvals ADD COLUMN IF NOT EXISTS mode VARCHAR(16) NOT NULL DEFAULT 'sequence'")


def downgrade() -> None:
    op.execute("ALTER TABLE event_approvals DROP COLUMN IF EXISTS mode")
