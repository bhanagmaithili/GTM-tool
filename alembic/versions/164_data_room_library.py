"""Data room, rebuilt: what an item is for, who may see it outside Beacon, and how much it's used.

New columns on ``data_room_items`` (every existing item keeps its title, link,
category, thumbnail and creator):

- ``description``: a line on what the item is and when to use it.
- ``stages``: the deal stages it's for (pipeline stage ids), so a deal shows
  the content for where it is.
- ``tags``: free labels such as a competitor, persona or industry.
- ``internal``: kept out of anything sent to a customer, Zippy's drafts
  included. Existing knowledge-pool docs and client call recordings start
  internal; decks, demo videos and post-POC collateral start shareable.
- ``pinned``: shown first.
- ``uses`` and ``last_used_at``: opened or copied, to rank what people reach for.

Revision ID: 164
Revises: 163
Create Date: 2026-10-27
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "164"
down_revision = "163"
branch_labels = None
depends_on = None

TABLE = "data_room_items"


def upgrade() -> None:
    op.add_column(TABLE, sa.Column("description", sa.Text(), nullable=True))
    op.add_column(TABLE, sa.Column("stages", postgresql.ARRAY(sa.String()), nullable=False, server_default="{}"))
    op.add_column(TABLE, sa.Column("tags", postgresql.ARRAY(sa.String()), nullable=False, server_default="{}"))
    op.add_column(TABLE, sa.Column("internal", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column(TABLE, sa.Column("pinned", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column(TABLE, sa.Column("uses", sa.Integer(), nullable=False, server_default="0"))
    op.add_column(TABLE, sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True))
    # Internal SOPs and recordings of other clients' calls must never reach a customer.
    op.execute(f"UPDATE {TABLE} SET internal = true WHERE category IN ('documentation', 'demo_recordings')")


def downgrade() -> None:
    for column in ("last_used_at", "uses", "pinned", "internal", "tags", "stages", "description"):
        op.drop_column(TABLE, column)
