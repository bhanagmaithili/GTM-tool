"""A LinkedIn message a rep typed and pressed Send on goes through Watchtower's queue with no draft behind it.

Revision ID: 226
Revises: 225
Create Date: 2026-11-02

Only loosens one column: nothing on the queue changes, and the queue is empty on production as this is written.
"""
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "226"
down_revision = "225"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("linkedin_send_queue", "draft_id", existing_type=postgresql.UUID(as_uuid=True), nullable=True)


def downgrade() -> None:
    op.execute("DELETE FROM linkedin_send_queue WHERE draft_id IS NULL")
    op.alter_column("linkedin_send_queue", "draft_id", existing_type=postgresql.UUID(as_uuid=True), nullable=False)
