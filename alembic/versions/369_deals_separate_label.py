"""deals.separate_label: what makes a deal a legitimate SEPARATE deal at an account that already has one.

Revision ID: 369
Revises: 367
Create Date: 2026-11-10

One open deal per account (Rakesh, 10 Nov): a second open deal is allowed only as a separate thread, with a short label. Nullable; no
backfill (existing exceptions are labelled by a reviewed list). Number from Deploy's file; re-point down_revision if the train moved.
"""
import sqlalchemy as sa
from alembic import op

revision = "369"
down_revision = "367"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("deals", sa.Column("separate_label", sa.String(40), nullable=True))


def downgrade() -> None:
    op.drop_column("deals", "separate_label")
