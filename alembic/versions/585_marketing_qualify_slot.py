"""Marketing lead qualification gets its own Studio slot (Rakesh, 16 Nov 2026): marketing.qualify, seeded OFF.

Revision ID: 585
Revises: 584
Create Date: 2026-11-16

Lead qualification is separate from account research (sourcing.qualify, unchanged): its own Studio workflow, so spend and logic are tracked and edited
apart. The row is seeded disabled with no agent id and no webhook; until an admin sets it up and turns it on, a new lead waits for a person and nothing
is lost. Data only, idempotent. The number is a placeholder: Build re-parents it onto its train (down_revision is main's head when this was written).
"""
import sqlalchemy as sa
from alembic import op

revision = "585"
down_revision = "584"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.get_bind().execute(sa.text("INSERT INTO studio_job_slots (key, kind, studio_id, enabled, schedule) VALUES ('marketing.qualify', 'workflow', NULL, false, '') ON CONFLICT (key) DO NOTHING"))


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM studio_job_slots WHERE key = 'marketing.qualify'"))
