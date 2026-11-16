"""LinkedIn lead form relay switch: lead_automation.linkedin_relay_on (16 Nov 2026), seeded OFF.

Revision ID: 653
Revises: 652
Create Date: 2026-11-16

With it on, a row the LinkedIn lead sheet posts to /api/v1/linkedin-leads is also relayed into the lead inbox (its campaign, one lead per sheet row). Off,
nothing changes. The number is a placeholder: Build re-parents it onto its train.
"""
import sqlalchemy as sa
from alembic import op

revision = "653"
down_revision = "652"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("lead_automation", sa.Column("linkedin_relay_on", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("lead_automation", "linkedin_relay_on")
