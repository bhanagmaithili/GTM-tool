"""Events logistics: a section of an event's Logistics tab can be marked Not Applicable.

Revision ID: 916
Revises: 911
Create Date: 2026-11-24

Schema only, additive, reversible, no backfill, no seed, no switch:
  * events.logistics_not_applicable: text[] NOT NULL, default '{}': the section ids (travel, booth, goodies, shipments, promotion, onsite) marked Not Applicable for that event. Every existing event gets an empty list.
Downgrade drops the column.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "916"
down_revision = "911"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("events", sa.Column("logistics_not_applicable", postgresql.ARRAY(sa.String(16)), nullable=False, server_default="{}"))


def downgrade() -> None:
    op.drop_column("events", "logistics_not_applicable")
