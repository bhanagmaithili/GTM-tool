"""Intent watchlist: count checks that came back without a result, for the Intent tracking card's "check failing" (4 Nov).

A good result sets failed_checks back to 0 (intent/results.py). A flag nobody's checked in 7 days stops counting at read time and
the reconcile clears it (intent/schedule.py triggered, intent/watchlist.py), so no data change is needed here.

Revision ID: 289
Revises: 291
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "289"
down_revision = "291"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("intent_watch", sa.Column("failed_checks", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("intent_watch", sa.Column("last_failed_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column("intent_watch", "last_failed_at")
    op.drop_column("intent_watch", "failed_checks")
