"""Google sync: the GA4 event name that counts a finished ROI calculator (A9-3).

Revision ID: 735
Revises: 734
Create Date: 2026-11-17

Placeholder number until Build renumbers it. Empty by default: the calculator is not counted until someone enters the event name.
"""

import sqlalchemy as sa
from alembic import op

revision = "735"
down_revision = "734"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("marketing_google_sync", sa.Column("calculator_event", sa.String(100)))


def downgrade() -> None:
    op.drop_column("marketing_google_sync", "calculator_event")
