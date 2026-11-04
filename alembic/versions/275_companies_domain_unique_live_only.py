"""A deleted account's domain can go to a new account: drop 001's all-rows unique index on companies.domain.

Migration 114 made lower(domain) unique on live rows only (ix_companies_lower_domain_unique) so a domain can be
reused after its account is deleted, but 001's ix_companies_domain stayed unique on every row, deleted ones
included. Sourcing then failed on appzen.com (4 Nov) and option C skipped such domains; Rakesh chose the permanent
fix (option A): the live-only index is the one rule, and a fresh account sits beside the deleted one, which stays
deleted. The plain index on domain stays for lookups.

Downgrade puts the all-rows unique index back; it fails if a live and a deleted account share a domain by then.

Revision ID: 275
Revises: 273
"""
from __future__ import annotations

from alembic import op

revision = "275"
down_revision = "273"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_index("ix_companies_domain", table_name="companies")
    op.create_index("ix_companies_domain", "companies", ["domain"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_companies_domain", table_name="companies")
    op.create_index("ix_companies_domain", "companies", ["domain"], unique=True)
