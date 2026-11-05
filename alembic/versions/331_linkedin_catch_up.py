"""LinkedIn catch-up for Watchtower 0.3.9: what a rep's reads brought in, and a key so the same message is never counted twice (Rakesh, 5 Nov).

Revision ID: 331
Revises: 329
Create Date: 2026-11-05

* linkedin_observed_key: a hash of rep, person, direction, label and the message, so a conversation re-read (or a catch-up sent twice) adds
  nothing. Only the hash is kept, never the text.
* linkedin_send_rep: counters for the rep's catch-up status.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "331"
down_revision = "329"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "linkedin_observed_key",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("rep_user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("contact_id", UUID(as_uuid=True), sa.ForeignKey("contacts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("key", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ux_linkedin_observed_key", "linkedin_observed_key", ["rep_user_id", "key"], unique=True)
    op.add_column("linkedin_send_rep", sa.Column("sweep_received", sa.Integer(), nullable=True))
    op.add_column("linkedin_send_rep", sa.Column("monitor_conversations", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("linkedin_send_rep", sa.Column("monitor_matched", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("linkedin_send_rep", sa.Column("backfilled", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    for column in ("backfilled", "monitor_matched", "monitor_conversations", "sweep_received"):
        op.drop_column("linkedin_send_rep", column)
    op.drop_index("ux_linkedin_observed_key", table_name="linkedin_observed_key")
    op.drop_table("linkedin_observed_key")
