"""Email reaches the CRM only from the team's own connected mailboxes (owner decision, 2026-10-27).

Zippy CC (reps CC'ing zippy+<alias>@beacon.li, read from one shared mailbox) is retired: each
rep's connected Gmail is read instead. Nothing already logged changes: deals and accounts keep
their ``email_cc_alias`` values, every email the shared mailbox filed stays where it is, and the
old ``zippy_only_email_sync`` key stays in the sync settings JSON, which nothing reads any more.

- ``email_never_log``: addresses (``someone@firm.com``) and domains (``firm.com``) whose email is
  never logged, however it reaches a mailbox. A row with no ``user_id`` applies to everyone's
  mailbox and is kept by admins and the sales head; a row with one applies only to that person's
  mailbox, so anyone can keep a personal correspondent out of the CRM.

Revision ID: 168
Revises: 167
Create Date: 2026-10-27
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "168"
down_revision = "167"
branch_labels = None
depends_on = None

UUID = postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.create_table(
        "email_never_log",
        sa.Column("id", UUID, primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("value", sa.String(320), nullable=False),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE")),
        sa.Column("created_by_id", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("value = lower(value) AND value <> ''", name="ck_email_never_log_value"),
    )
    op.create_index("uq_email_never_log_everyone", "email_never_log", ["value"], unique=True, postgresql_where=sa.text("user_id IS NULL"))
    op.create_index("uq_email_never_log_person", "email_never_log", ["user_id", "value"], unique=True, postgresql_where=sa.text("user_id IS NOT NULL"))


def downgrade() -> None:
    op.drop_table("email_never_log")
