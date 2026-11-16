"""What's new: approvers can approve a whole group of imported accounts at once, the import shows what is in the list, approvers get an in-app alert (Rakesh, 16 Nov).

Revision ID: 584
Revises: 578
Create Date: 2026-11-16

No schema change: a What's new row only (the alert rule lives in code and ships OFF, so it needs no seed row). The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "584"
down_revision = "578"
branch_labels = None
depends_on = None

VERSION = "v5.54-evreviewbc"
_NOTE = "Reviewing imported event accounts is faster. People who may approve accounts can now approve a whole group at once: each group shows how many are waiting, how many can be approved together and how many need a look, and one button approves only the ones with no flags after you confirm the count. Accounts that need a look (set aside, on hold, Partnerships-only, or not yet linked) are still decided one by one. Before you send an import to review, it now shows what is in the list: how many are customers, already prospected, in a live deal, set aside or on hold, and more. Approvers can also get an in-app alert when accounts wait, if an admin switches it on. Nothing is sent to anyone."
_NOTES = {"ae": _NOTE, "sdr": _NOTE, "marketing": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"events-review-bulk": ["marketing", "ae", "sdr", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Approve event accounts together', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
