"""What's new: action items on the Control panel carry a type, a source and a status (Rakesh, 16 Nov).

Revision ID: 680
Revises: 679
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "680"
down_revision = "679"
branch_labels = None
depends_on = None

VERSION = "v5.73-ctrlroles"
_NOTES = {
    "admin": "On the Control panel an owner or approver can now be a role (Account owner, Product, Client step, Named answerer, Demo team, To assign, Host to name, Marketing agent), not only a person. Account owner follows the account an item is linked to. A role that no one has been chosen for shows as Unassigned and waits on a new queue on the Overview until an admin picks a person. The audits switch now explains what runs and what it costs, and asks you to confirm before it turns audit runs on. Nothing is sent from here.",
    "marketing": "Roles as owners and approvers are on the Control panel, for marketing admins. Your own Tasks and Review and send pages are unchanged.",
}
_SIMULATIONS = {"marketing-control-panel-roles": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Control panel roles', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
