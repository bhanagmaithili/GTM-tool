"""Control panel: a channel can point at another motion (Ask 25).

Revision ID: 713
Revises: 712
Create Date: 2026-11-16

One nullable column on mp_channel. The Be there channel named Events is pointed at the Events motion; nothing else changes (its state stays as it is). The number is a
placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op

revision = "713"
down_revision = "712"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("mp_channel", sa.Column("points_to_motion", sa.String(40), nullable=True))
    op.get_bind().execute(sa.text(
        "UPDATE mp_channel SET points_to_motion = 'events' WHERE name = 'Events' "
        "AND motion_id IN (SELECT id FROM mp_motion WHERE key = 'be-there') AND EXISTS (SELECT 1 FROM mp_motion WHERE key = 'events')"))


def downgrade() -> None:
    op.drop_column("mp_channel", "points_to_motion")
