"""An event promotion item can open a linked Review and send piece (E46-3).

Revision ID: 723
Revises: 721
Create Date: 2026-11-17

Adds event_promotions.piece_id (nullable, set to NULL if the piece is deleted). The number is a placeholder until Build renumbers it onto its train.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "723"
down_revision = "721"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "event_promotions",
        sa.Column(
            "piece_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("content_pieces.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("event_promotions", "piece_id")
