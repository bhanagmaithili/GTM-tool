"""Settings → Prompts: how the team wants its emails and LinkedIn notes written, in one place.

A row exists only for a prompt someone has changed. The starting wording lives in the code, so it can improve for
everyone who hasn't made it their own.

Revision ID: 193
Revises: 192
Create Date: 2026-10-31
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "193"
down_revision = "192"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "prompt_settings",
        sa.Column("key", sa.String(32), primary_key=True),
        sa.Column("instructions", sa.Text(), nullable=False),
        sa.Column("samples", JSONB(), nullable=False, server_default="[]"),
        sa.Column("updated_by_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("prompt_settings")
