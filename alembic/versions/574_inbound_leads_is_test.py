"""A test lead runs the whole flow: inbound_leads.is_test (16 Nov 2026).

Revision ID: 574
Revises: 573
Create Date: 2026-11-16

A lead from an internal address used to be parked with status "test" and nothing ran. Now it keeps the status the flow gives it (pending, marketing_lead,
not_a_fit) and is flagged is_test, so qualification, acceptance, the SDR hand-out and the sequence all run, while the lead is listed under Tests and left out of
every count. Rows already parked as "test" are flagged too and keep their status. The number is a placeholder: Build re-parents it onto its train.
"""
import sqlalchemy as sa
from alembic import op

revision = "574"
down_revision = "573"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("inbound_leads", sa.Column("is_test", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.execute("UPDATE inbound_leads SET is_test = true WHERE status = 'test'")


def downgrade() -> None:
    op.drop_column("inbound_leads", "is_test")
