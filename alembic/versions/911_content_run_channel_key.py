"""Marketing S2: a slot run can hang on a channel instead of a sequence (create_ahead for a new-flow channel).

Revision ID: 911
Revises: 910
Create Date: 2026-11-21

Schema only, additive, reversible, no backfill, no seed, no switch:
  * content_sequence_runs.sequence_id becomes NULLABLE (a run made from a channel's own template has no sequence).
  * content_sequence_runs.channel_key: new nullable column (the channel's normalised name), indexed. NULL on every existing run.
  * A partial unique index (channel_key, publish_on) where sequence_id is null keeps create_ahead idempotent for channel-keyed slots. The existing (sequence_id, period_start) key is untouched.
Downgrade deletes any channel-keyed run (sequence_id null) first, because the old column cannot hold them, then restores NOT NULL and drops the column and indexes.
"""

import sqlalchemy as sa
from alembic import op

revision = "911"
down_revision = "910"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("content_sequence_runs", "sequence_id", existing_type=sa.UUID(), nullable=True)
    op.add_column("content_sequence_runs", sa.Column("channel_key", sa.String(160), nullable=True))
    op.create_index("ix_content_sequence_runs_channel_key", "content_sequence_runs", ["channel_key"])
    op.create_index(
        "uq_content_run_channel_slot",
        "content_sequence_runs",
        ["channel_key", "publish_on"],
        unique=True,
        postgresql_where=sa.text("sequence_id IS NULL"),
    )


def downgrade() -> None:
    op.execute("DELETE FROM content_sequence_runs WHERE sequence_id IS NULL")
    op.drop_index("uq_content_run_channel_slot", table_name="content_sequence_runs")
    op.drop_index("ix_content_sequence_runs_channel_key", table_name="content_sequence_runs")
    op.drop_column("content_sequence_runs", "channel_key")
    op.alter_column("content_sequence_runs", "sequence_id", existing_type=sa.UUID(), nullable=False)
