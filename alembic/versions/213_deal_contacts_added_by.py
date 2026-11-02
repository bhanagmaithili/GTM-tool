"""Remember who put a stakeholder on a deal by hand, apart from the ones a sync added.

Revision ID: 213
Revises: 212
Create Date: 2026-11-01

A sync adds the people on a meeting or thread it linked to a deal, and a wrong link then brings the wrong people with
it. Whether a stakeholder belongs to the deal's account (``gtm.platform.account_check``) depends on who added them:
anyone a person added by hand belongs, an advisor or a consultant included. Nothing recorded the difference, because a
hand-added stakeholder with no role looks like a synced one.

Additive and nullable: a sync leaves it empty. Rows from before it count as added by hand when they carry a role other
than ``auto_linked``: only people choose a role (the stakeholder picker, a call disposition, an alert's "add to deal"),
and the account linker's own rows carry ``auto_linked``. The check reads that rule itself, so there is nothing to
backfill and nothing that was added by hand today stops belonging.
"""
import sqlalchemy as sa
from alembic import op

revision = "213"
down_revision = "212"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("deal_contacts", sa.Column("added_by_user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True))


def downgrade() -> None:
    op.drop_column("deal_contacts", "added_by_user_id")
