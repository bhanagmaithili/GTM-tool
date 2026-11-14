"""How the model read a reply: enrollments.reply_outcome (14 Nov).

Revision ID: 487
Revises: 486
Create Date: 2026-11-14

One nullable column, empty for every row. It is filled only when the reply tone read (outreach/reply_tone.py) is switched on and reads a new reply; nothing
is backfilled by this migration. A rep's own reply_tone outranks it, and the campaign funnel reads both.
"""
import sqlalchemy as sa
from alembic import op

revision = "487"
down_revision = "486"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("enrollments", sa.Column("reply_outcome", sa.String(16), nullable=True))


def downgrade() -> None:
    op.drop_column("enrollments", "reply_outcome")
