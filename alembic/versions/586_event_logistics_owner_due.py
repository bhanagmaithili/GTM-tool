"""Owner and due date on booth items and shipments, a due date on travellers (16 Nov).

Revision ID: 586
Revises: 585
Create Date: 2026-11-16

Nullable columns only, on small tables; nothing is backfilled and the workspace column is untouched. The number is a placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "586"
down_revision = "585"
branch_labels = None
depends_on = None

_OWNER = lambda: sa.Column("owner_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)  # noqa: E731


def upgrade() -> None:
    for table in ("event_booth_items", "event_shipments"):
        op.add_column(table, _OWNER())
        op.add_column(table, sa.Column("due_date", sa.Date(), nullable=True))
    op.add_column("event_travellers", sa.Column("due_date", sa.Date(), nullable=True))


def downgrade() -> None:
    op.drop_column("event_travellers", "due_date")
    for table in ("event_shipments", "event_booth_items"):
        op.drop_column(table, "due_date")
        op.drop_column(table, "owner_id")
