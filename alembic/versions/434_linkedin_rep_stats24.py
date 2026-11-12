"""LinkedIn sending: each rep's Watchtower's own last-24-hour numbers.

Revision ID: 434
Revises: 432
Create Date: 2026-11-12

Two nullable columns on linkedin_send_rep, empty on deploy: stats24 (what the X-Beacon-Stats header said) and when it was said.
Number and parent from CRM Agent: Build re-parents (432 for now; 433 is another branch's What's new).
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "434"
down_revision = "432"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("linkedin_send_rep", sa.Column("stats24", postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.add_column("linkedin_send_rep", sa.Column("stats24_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column("linkedin_send_rep", "stats24_at")
    op.drop_column("linkedin_send_rep", "stats24")
