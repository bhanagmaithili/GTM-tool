"""What's new: a deal email never copies the person sending it (AEs and SDRs; Sandeep's feedback, "Fix on priority", 4 Nov).

Revision ID: 274
Revises: 271
Create Date: 2026-11-04

No schema change: a What's new row only. The rule is dealcycle/copies.py.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "274"
down_revision = "271"
branch_labels = None
depends_on = None

VERSION = "v4.32-deal-cc"
_REP = (
    "You're no longer copied on your own deal emails. When a deal cycle email goes from you, your own addresses come off its cc, "
    "including any send-as alias. The deal's other owner is still copied, so an SDR's intro still copies the AE. If you're the AE and "
    "the SDR on a deal, its emails go with nobody in copy unless you add someone."
)
_NOTES = {"ae": _REP, "sdr": _REP}
_SIMULATIONS = {"deal-brief-and-intro": ["ae", "sdr"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'You''re not copied on your own deal emails', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 4), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
