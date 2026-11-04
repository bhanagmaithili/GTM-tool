"""Prospect review before assign (spec 51): an ICP verdict on the account, who decides a waiting prospect, retries, Not a fit.

Revision ID: 253
Revises: 264
Create Date: 2026-11-04

- ``companies`` gains the account's own verdict (icp_verdict, icp_motion, icp_tier, icp_reason, icp_checked_at/by) and
  ``icp_check``: needed, checking, done or failed. NULL is an account from before 51, grandfathered unless the CSV upload
  flagged it pending_icp_review (accounts/icp.py works that out on read, so nothing existing is rewritten).
- ``contacts`` gains review_owner_id (the rep who ran a retry decides what it found) and rejected_reason.
- ``account_not_a_fit``: each Not a fit, with what its prospects were, so an admin can undo exactly that.
- ``prospect_retry``: retries per account per rep, and how many an admin allows.
- The ``sourcing.qualify`` slot (Sourcing 3, a list of domains), OFF: nothing runs or spends credits until an admin sets it
  up and turns it on (Rakesh, 4 Nov). Until then an admin or Annie sets the verdict on the account.

Revises 267 for now; whoever merges re-points ``down_revision`` at main's single head, so the chain keeps one head.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "253"
down_revision = "264"
branch_labels = None
depends_on = None

VERSION = "v4.27-review"
_REPS = (
    "Prospects waiting for review now show only to the person who decides them. Before an account is assigned that's Annie; "
    "after, it's the account's AE (its SDR when there's no AE). On an account you own, Retry prospecting looks once more for "
    "people, passing in everyone already there or rejected, and what it finds waits for your review only. It uses MoltSets "
    "credits, so it's one retry per account unless an admin allows another."
)
_NOTES = {
    "ae": _REPS,
    "sdr": _REPS,
    "annie": (
        "Account Backlog shows \"N prospects need your review\" on an account with people waiting. Click it to approve or reject each "
        "one, or change their buying role, before you assign. Assign tells you if any are still waiting; what's left goes to the AE. "
        "An account added by hand or from a CSV needs an ICP verdict before it's prospected: set it on the account. Not a fit (in the "
        "bulk bar of Prospects, Account Backlog and Sales Sourcing) parks an account and rejects its prospects with the reason."
    ),
    "admin": (
        "Accounts added by hand or from a CSV need an ICP verdict before prospecting runs or their people show in a queue. The "
        "sourcing.qualify job (Sourcing 3) is off; until it's on, set the verdict on the account. Not a fit rejects an account's "
        "prospects with the reason, and only an admin can undo it, which restores exactly what it rejected. On an account you can "
        "allow a rep one more Retry prospecting."
    ),
}
_SIMULATIONS = {"annie-review-before-assign": ["annie", "admin"], "rep-retry-prospecting": ["ae", "sdr"]}


def upgrade() -> None:
    op.add_column("companies", sa.Column("icp_check", sa.String(12)))
    op.add_column("companies", sa.Column("icp_verdict", sa.String(16)))
    op.add_column("companies", sa.Column("icp_motion", sa.String(8)))
    op.add_column("companies", sa.Column("icp_verdict_tier", sa.String(4)))
    op.add_column("companies", sa.Column("icp_reason", sa.Text()))
    op.add_column("companies", sa.Column("icp_checked_at", sa.DateTime()))
    op.add_column("companies", sa.Column("icp_checked_by_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")))
    op.create_check_constraint("ck_companies_icp_check", "companies", "icp_check IS NULL OR icp_check IN ('needed', 'checking', 'done', 'failed')")
    op.create_index("ix_companies_icp_check", "companies", ["icp_check"], postgresql_where=sa.text("icp_check IN ('needed', 'checking', 'failed')"))

    op.add_column("contacts", sa.Column("review_owner_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")))
    op.add_column("contacts", sa.Column("rejected_reason", sa.Text()))

    op.create_table(
        "account_not_a_fit",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("company_id", UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("prev_status", sa.String()),
        sa.Column("prev_reason", sa.Text()),
        sa.Column("prospects", JSONB(), nullable=False, server_default="[]"),
        sa.Column("by_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("undone_at", sa.DateTime()),
        sa.Column("undone_by_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
    )
    op.create_index("ix_account_not_a_fit_open", "account_not_a_fit", ["company_id"], postgresql_where=sa.text("undone_at IS NULL"))

    op.create_table(
        "prospect_retry",
        sa.Column("company_id", UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("used", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("allowed", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("last_run_id", UUID(as_uuid=True)),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )

    bind = op.get_bind()
    bind.execute(sa.text("INSERT INTO studio_job_slots (key, kind, studio_id, enabled, schedule) VALUES ('sourcing.qualify', 'workflow', NULL, false, '') ON CONFLICT (key) DO NOTHING"))
    bind.execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Prospects reviewed before assign', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 4), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    bind.execute(sa.text("DELETE FROM studio_job_slots WHERE key = 'sourcing.qualify' AND webhook_sealed IS NULL"))
    op.drop_table("prospect_retry")
    op.drop_table("account_not_a_fit")
    op.drop_column("contacts", "rejected_reason")
    op.drop_column("contacts", "review_owner_id")
    op.drop_index("ix_companies_icp_check", table_name="companies")
    op.drop_constraint("ck_companies_icp_check", "companies", type_="check")
    for column in ("icp_checked_by_id", "icp_checked_at", "icp_reason", "icp_verdict_tier", "icp_motion", "icp_verdict", "icp_check"):
        op.drop_column("companies", column)
