"""Who logged a meeting's outcome: a rep ('manual'), or the hourly job that marks a meeting held from what happened after
it ('recording', 'stage_move' or 'email'). The job only touches meetings with nothing logged and no source, and any rep
edit of the outcome sets 'manual', so a rep's call is never overridden. Existing outcomes stay NULL (logged before this).

Revision ID: 177
Revises: 176
Create Date: 2026-10-28
"""
import sqlalchemy as sa
from alembic import op

revision = "177"
down_revision = "176"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("meetings", sa.Column("outcome_source", sa.String(length=16), nullable=True))
    op.create_check_constraint("ck_meetings_outcome_source", "meetings", "outcome_source IN ('manual', 'recording', 'stage_move', 'email')")


def downgrade() -> None:
    op.drop_constraint("ck_meetings_outcome_source", "meetings", type_="check")
    op.drop_column("meetings", "outcome_source")
