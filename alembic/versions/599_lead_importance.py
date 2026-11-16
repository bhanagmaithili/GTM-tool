"""A marketing lead carries how important it looks (Rakesh, 16 Nov 2026): the Marketing Lead Qualifier's importance (A/B/C) and its reason.

Revision ID: 599
Revises: 598
Create Date: 2026-11-16

Two nullable columns on inbound_leads. Nothing is backfilled: leads qualified before this show no importance. Reversible. The number is a placeholder:
Build re-parents it onto its train.
"""
import sqlalchemy as sa
from alembic import op

revision = "599"
down_revision = "598"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("inbound_leads", sa.Column("importance", sa.String(16), nullable=True))
    op.add_column("inbound_leads", sa.Column("importance_reason", sa.Text(), nullable=True))
    op.create_index("ix_inbound_leads_importance", "inbound_leads", ["importance"])


def downgrade() -> None:
    op.drop_index("ix_inbound_leads_importance", table_name="inbound_leads")
    op.drop_column("inbound_leads", "importance_reason")
    op.drop_column("inbound_leads", "importance")
