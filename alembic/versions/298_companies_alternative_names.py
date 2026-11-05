"""Accounts' alternative names: other names signals call an account by, confirmed by a person (Rakesh's Unmatched cross-check, 5 Nov).

Revision ID: 298
Revises: 297
Create Date: 2026-11-05

companies.alternative_names (JSONB list, nullable, like additional_domains). Filled by the re-match tool's --links on --apply, and read
by watchtower/accounts_match.py, which matches them like the account's name, in the shared-name rule too. No backfill; nothing is shown
on screen, so no What's new.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "298"
down_revision = "297"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("companies", sa.Column("alternative_names", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("companies", "alternative_names")
