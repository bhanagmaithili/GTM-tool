"""Marketing Phase 1, T1: a channel's setup and its new-flow flag (21 Nov).

Revision ID: 906
Revises: 905
Create Date: 2026-11-21

Schema only: mp_channel.setup (JSONB, default {}) holds the typed setup sections a channel's setup page saves (output schedule, people extras, content template, destination, research inputs,
notifications, AI-answers tracking, communities, the step template); mp_channel.new_flow (boolean, default false) says whether the channel uses the new content flow. Both default to
'nothing set' and 'off', so every existing row reads exactly as before. Category, channel type and 'motions it feeds' are NOT columns: the code works them out. No data is written, nothing is sent.
Number and parent are placeholders; Build renumbers on assembly.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "906"
down_revision = "905"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("mp_channel", sa.Column("setup", postgresql.JSONB(), server_default=sa.text("'{}'::jsonb"), nullable=False))
    op.add_column("mp_channel", sa.Column("new_flow", sa.Boolean(), server_default=sa.text("false"), nullable=False))


def downgrade() -> None:
    op.drop_column("mp_channel", "new_flow")
    op.drop_column("mp_channel", "setup")
