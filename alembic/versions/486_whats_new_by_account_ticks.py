"""What's new: By account on Prospects has checkboxes; the Accounts choice in Group is gone (14 Nov).

Revision ID: 486
Revises: 485
Create Date: 2026-11-14

Rakesh meant checkboxes on By account, not a third Group choice. No schema change: a What's new row only. Build renumbers in landing order.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "486"
down_revision = "485"
branch_labels = None
depends_on = None

VERSION = "v5.22-acct-ticks"
_NOTE = "Prospects: the Accounts choice in the Group switch is gone (added by mistake). By account now has checkboxes: one beside each person and one on each account row that ticks everyone at that account. Whatever you tick goes to the same bar as the People view, including Add to sequence, and the Designation filter and the other Prospects filters work inside By account. People and By account are otherwise unchanged. If you had picked Accounts, Prospects opens on People; the Accounts page itself has not changed."
_NOTES = {"ae": _NOTE, "sdr": _NOTE, "partner": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"rep-by-account-checkboxes": ["ae", "sdr", "partner"], "admin-by-account-checkboxes": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'By account on Prospects has checkboxes', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
