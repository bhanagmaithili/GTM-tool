"""What's new: upload a LinkedIn lead form's CSV into the Lead inbox (16 Nov 2026).

Revision ID: 662
Revises: 661
Create Date: 2026-11-16

No schema change: a What's new row only (lead approvers). The number is a placeholder until Build renumbers it onto its train.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "662"
down_revision = "661"
branch_labels = None
depends_on = None

VERSION = "v5.44-licsv"
_ADMIN = "Lead inbox has a new button, LinkedIn form CSV. Download a lead form's leads from LinkedIn Campaign Manager, name the form, and Check the file: it says how many leads would be added, how many are already there and which rows can't be taken, and writes nothing. Then Add the leads: each waits in the Lead inbox under that form (its campaign), is qualified and followed up like any other lead, and nothing is sent. The same file twice adds nothing."
_NOTES = {"admin": _ADMIN}
_SIMULATIONS = {"admin-linkedin-csv-upload": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'LinkedIn lead form upload', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
