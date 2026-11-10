"""Phone-token count: when to stop trusting Studio's last report, and a count an admin can type.

Revision ID: 386
Revises: 385
Create Date: 2026-11-10

Studio's last count was from 5 Nov (0 left), so the CRM kept phone off after MoltSets had 364 again. A count older than ``tokens_stale_hours`` is now unknown, and an admin can type the current one until the next Studio report. Number from Deploy.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "386"
down_revision = "385"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("enrichment_settings", sa.Column("tokens_stale_hours", sa.Integer(), nullable=False, server_default="24"))
    op.add_column("enrichment_settings", sa.Column("tokens_override", sa.Integer(), nullable=True))
    op.add_column("enrichment_settings", sa.Column("tokens_override_at", sa.DateTime(), nullable=True))
    op.add_column("enrichment_settings", sa.Column("tokens_override_by_id", postgresql.UUID(as_uuid=True), nullable=True))


def downgrade() -> None:
    for name in ("tokens_override_by_id", "tokens_override_at", "tokens_override", "tokens_stale_hours"):
        op.drop_column("enrichment_settings", name)
