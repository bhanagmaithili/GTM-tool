"""event_accounts.research: why a company found by the fit research is on an event's list (F6).

Revision ID: 780
Revises: 721
Create Date: 2026-11-17

ADD COLUMN event_accounts.research JSONB NULL (evidence label, titles, source link, ICP verdict, persona match, role, edition). The numbers are placeholders;
Build/CRM Agent re-chain them when the stack is assembled.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "780"
down_revision = "721"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("event_accounts", sa.Column("research", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("event_accounts", "research")
