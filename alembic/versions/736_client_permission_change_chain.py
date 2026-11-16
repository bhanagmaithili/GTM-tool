"""Client permissions: a change that widens use waits for approval steps (X-6 f, D37-4).

Revision ID: 736
Revises: 735
Create Date: 2026-11-17

Six nullable columns on client_permissions (the proposed change, its steps, the current step, who is next, who proposed it and when) and the What's new row 'Permission steps' (idempotent). Placeholder
number ("renumber by Build"). Stacked on X-6 (e); the X-6, facts and Brief migrations are all placeholders, so Build renumbers them in landing order.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "736"
down_revision = "735"
branch_labels = None
depends_on = None

VERSION = "v5.56-mktpermstep"
_NOTES = {"marketing": "A change that widens what we may use of a customer (a new permission, a wider scope, a later end date) can now go through approval steps: the account owner, then the keeper, then the final approver. Set the steps in Approval settings (Change to a client permission) or fill them in with Suggested chains. Until it is approved the permission stays exactly as it was; withdrawing or declining one still takes effect at once. Nothing is sent."}
_SIMULATIONS = {"marketing-permission-steps": ["marketing"]}


def upgrade() -> None:
    op.add_column("client_permissions", sa.Column("pending", postgresql.JSONB(), nullable=True))
    op.add_column("client_permissions", sa.Column("chain", postgresql.JSONB(), nullable=True))
    op.add_column("client_permissions", sa.Column("chain_step", sa.Integer(), server_default="0", nullable=False))
    op.add_column("client_permissions", sa.Column("approver_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True))
    op.add_column("client_permissions", sa.Column("pending_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True))
    op.add_column("client_permissions", sa.Column("pending_at", sa.DateTime(), nullable=True))
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Permission steps', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    for column in ("pending_at", "pending_by_id", "approver_id", "chain_step", "chain", "pending"):
        op.drop_column("client_permissions", column)
