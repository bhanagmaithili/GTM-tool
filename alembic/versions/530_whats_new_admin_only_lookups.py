"""What's new: Re-enrich and Validate email are for admins; reps can still accept or skip a flagged address (Rakesh, 15 Nov).

Revision ID: 530
Revises: 529
Create Date: 2026-11-15

No schema change: a What's new row only. The number is a placeholder until Deploy renumbers it onto its train.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "530"
down_revision = "529"
branch_labels = None
depends_on = None

VERSION = "v5.23-admin-look"
_REP = "Re-enrich and Validate email are now for admins only, so you no longer see those buttons. On a call with no number you see No number on file and a line saying an admin can look it up; you can still add a number by hand. You still see what a check found and whether an address can be sent to, and on a flagged address you can still choose Send anyway or Skip this person yourself. Nothing new stops a send."
_ADMIN = "Re-enrich and Validate email now work for admins only, on every screen: a campaign's People tab, the call queue, My Day, the Prospects page and a prospect's page. They also work while you are viewing as a rep, where viewing as already allowed them, and are booked to you. Reps no longer see the buttons; they still see the results, and can still choose Send anyway or Skip this person on a flagged address."
_PARTNER = "In Partnerships too, Re-enrich and Validate email are now for admins only. If you are not an admin you no longer see those buttons. You still see what a check found, and on a flagged address you can still choose Send anyway or Skip this person yourself."
_NOTES = {"ae": _REP, "sdr": _REP, "admin": _ADMIN, "partner": _PARTNER}
_SIMULATIONS = {"rep-admin-only-lookups": ["ae", "sdr"], "admin-admin-only-lookups": ["admin"], "partner-admin-only-lookups": ["partner"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Re-enrich and Validate email are for admins', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 15), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
