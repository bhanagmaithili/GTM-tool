"""What's new: the LinkedIn catch-up card for Watchtower 0.3.9, for reps and for Annie and admins helping them (Rakesh, 5 Nov).

Revision ID: 330
Revises: 325
Create Date: 2026-11-05

No schema change: a What's new row only. The card is frontend/src/features/settings/watchtower/CatchUpCard.tsx.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "330"
down_revision = "325"
branch_labels = None
depends_on = None

VERSION = "v4.50-catchup"
_REP = (
    "Settings → Connections has a LinkedIn catch-up: how many sent invitations and conversations Watchtower has told the CRM about and when, "
    "and the LinkedIn steps it still hasn't seen, each with a reason. I did this on LinkedIn is for one you know you sent; Redo puts it back in Review & send."
)
_ADMIN = (
    "Settings → Agents & Workflows → LinkedIn sending has the same LinkedIn catch-up for any rep you pick, so you can help them clear the steps "
    "Watchtower hasn't seen."
)
_NOTES = {"ae": _REP, "sdr": _REP, "admin": _ADMIN, "annie": _ADMIN}
_SIMULATIONS = {"rep-linkedin-catchup": ["ae", "sdr"], "admin-linkedin-catchup": ["admin", "annie"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'LinkedIn catch-up', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 5), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
