"""Mark sent on LinkedIn, checked by Watchtower before the campaign moves on (verify.py).

Revision ID: 257
Revises: 252
Create Date: 2026-11-04

One table for the checks, and ``checking`` as an open draft status (one open draft per run still holds while it waits). The switch, ``verify_mark_sent`` in LinkedIn sending settings, defaults to off in the code, so
nothing changes until an admin turns it on once Watchtower checks. Its What's new ships when it's switched on, not before.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "257"
down_revision = "252"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "linkedin_verify_check",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("draft_id", UUID(as_uuid=True), sa.ForeignKey("outreach_draft.id", ondelete="CASCADE"), nullable=False),
        sa.Column("rep_user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("action", sa.String(16), nullable=False),
        sa.Column("profile_url", sa.Text(), nullable=False),
        sa.Column("since_at", sa.DateTime(), nullable=False),
        sa.Column("prev_status", sa.String(16), nullable=False),
        sa.Column("note", sa.Text()),
        sa.Column("status", sa.String(16), nullable=False, server_default="checking"),
        sa.Column("detail", sa.Text()),
        sa.Column("seen_at", sa.DateTime()),
        sa.Column("checked_at", sa.DateTime()),
        sa.Column("watchtower_version", sa.String(32)),
        sa.Column("retries", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("resolved_at", sa.DateTime()),
    )
    op.create_index("ix_linkedin_verify_check_open", "linkedin_verify_check", ["rep_user_id", "created_at"], postgresql_where=sa.text("status = 'checking'"))
    op.create_index("ix_linkedin_verify_check_draft", "linkedin_verify_check", ["draft_id"])
    _statuses(OPEN + ("checking",), ALL + ("checking",))


OPEN = ("draft", "approved", "scheduled", "held")
ALL = ("draft", "approved", "scheduled", "sent", "skipped", "discarded", "failed", "held")


def _in(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{value}'" for value in values)


def _statuses(open_: tuple[str, ...], all_: tuple[str, ...]) -> None:
    op.drop_constraint("ck_outreach_draft_status", "outreach_draft", type_="check")
    op.create_check_constraint("ck_outreach_draft_status", "outreach_draft", f"status IN ({_in(all_)})")
    op.drop_index("ix_outreach_draft_open", table_name="outreach_draft")
    op.create_index("ix_outreach_draft_open", "outreach_draft", ["status"], postgresql_where=sa.text(f"status IN ({_in(open_)})"))
    op.drop_index("uq_outreach_draft_one_open_per_run", table_name="outreach_draft")
    op.create_index("uq_outreach_draft_one_open_per_run", "outreach_draft", ["run_id"], unique=True, postgresql_where=sa.text(f"run_id IS NOT NULL AND status IN ({_in(open_)})"))


def downgrade() -> None:
    op.execute("UPDATE outreach_draft d SET status = c.prev_status FROM linkedin_verify_check c WHERE c.draft_id = d.id AND c.status = 'checking' AND d.status = 'checking'")
    _statuses(OPEN, ALL)
    op.drop_table("linkedin_verify_check")
