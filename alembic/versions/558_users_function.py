"""users.function: a member's functions (events, content, seo_aeo, demand_gen, abm), a list, empty by default (Events P1, 15 Nov 2026).

Revision ID: 558
Revises: 520
Create Date: 2026-11-15

Provisional number: Build renumbers it in landing order. A JSONB array of any of events, content, seo_aeo, demand_gen, abm. Nobody is seeded; people
are tagged in Settings. Events (560) routes checklist tasks by it and the marketing workspace work may reuse it. Idempotent and reversible.
"""
import sqlalchemy as sa
from alembic import op

revision = "558"
down_revision = "520"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.get_bind().execute(sa.text("ALTER TABLE users ADD COLUMN IF NOT EXISTS function jsonb NOT NULL DEFAULT '[]'::jsonb"))


def downgrade() -> None:
    op.get_bind().execute(sa.text("ALTER TABLE users DROP COLUMN IF EXISTS function"))
