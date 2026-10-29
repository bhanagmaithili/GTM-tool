"""Which features people use: one row per person, feature and day they opened it, so Settings → Feature use can say
what the team relies on and what nobody touches. Append-only, with no foreign keys (like the access log), so it never
blocks deleting anything. Research, preps and Zippy are counted from their own records, not here.

Revision ID: 178
Revises: 177
Create Date: 2026-10-28
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "178"
down_revision = "177"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "feature_uses",
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("user_id", UUID(as_uuid=True), nullable=False),
        sa.Column("feature", sa.String(length=40), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("day", "user_id", "feature"),
    )
    op.create_index("ix_feature_uses_feature_day", "feature_uses", ["feature", "day"])


def downgrade() -> None:
    op.drop_index("ix_feature_uses_feature_day", table_name="feature_uses")
    op.drop_table("feature_uses")
