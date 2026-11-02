"""Let each person write a signature for their main mailbox.

Revision ID: 226
Revises: 225
Create Date: 2026-11-02

An outreach inbox already keeps one. The main mailbox had nowhere to, so email from it went out with none. Everyone starts
with none, so nothing that goes out changes when this ships.
"""
import sqlalchemy as sa
from alembic import op

revision = "226"
down_revision = "225"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("user_email_connections", sa.Column("signature", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("user_email_connections", "signature")
