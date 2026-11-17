"""Event follow-up sequences by rating (E49-2) and the post-event review with its decision (E49-1).

Revision ID: 856
Revises: 855
Create Date: 2026-11-17

Two new tables. The number is a placeholder until Build renumbers it onto its train.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "856"
down_revision = "855"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "event_followup_sequences",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "event_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("events.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("workspace", sa.String(16), nullable=False, server_default="marketing"),
        sa.Column("rating", sa.String(8), nullable=False),
        sa.Column(
            "sequence_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("sequences.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("people_enrolled", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("people_left_out", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("event_id", "workspace", "rating", name="uq_event_followup_rating"),
    )
    op.create_index("ix_event_followup_sequences_event_id", "event_followup_sequences", ["event_id"])
    op.create_table(
        "event_post_reviews",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "event_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("events.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("workspace", sa.String(16), nullable=False, server_default="sales"),
        sa.Column("due_on", sa.Date(), nullable=False),
        sa.Column("status", sa.String(12), nullable=False, server_default="scheduled"),
        sa.Column("asked_at", sa.DateTime(), nullable=True),
        sa.Column(
            "run_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("studio_run_log.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("reviewers", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("review", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("decision", sa.String(8), nullable=True),
        sa.Column("decision_note", sa.Text(), nullable=True),
        sa.Column(
            "decided_by_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("decided_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("event_id", "workspace", name="uq_event_post_review"),
    )


def downgrade() -> None:
    op.drop_table("event_post_reviews")
    op.drop_index("ix_event_followup_sequences_event_id", table_name="event_followup_sequences")
    op.drop_table("event_followup_sequences")
