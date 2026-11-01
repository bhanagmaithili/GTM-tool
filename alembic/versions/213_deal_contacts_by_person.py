"""Remember which stakeholders a person put on a deal, apart from the ones a sync did.

Revision ID: 213
Revises: 212
Create Date: 2026-11-01

A sync adds the people on a meeting or thread it linked to a deal, and a wrong link then brings the wrong people with
it. Whether a stakeholder belongs to the deal's account (``gtm.platform.account_check``) depends on who added them:
anyone a person added by hand belongs, an advisor or a consultant included, while a synced person is judged by their
address. Nothing recorded the difference, because a hand-added stakeholder with no role looks like a synced one.

Additive: ``by_person`` defaults to false, so every writer that doesn't know about it stays a sync. Existing rows
count as added by a person when they carry a role other than ``auto_linked``: only people choose a role (the deal's
stakeholder picker, a call disposition, an alert's "add to deal"), and the account linker's own rows carry
``auto_linked``.
"""
import sqlalchemy as sa
from alembic import op

revision = "213"
down_revision = "212"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("deal_contacts", sa.Column("by_person", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.execute("UPDATE deal_contacts SET by_person = true WHERE role IS NOT NULL AND role <> 'auto_linked'")


def downgrade() -> None:
    op.drop_column("deal_contacts", "by_person")
