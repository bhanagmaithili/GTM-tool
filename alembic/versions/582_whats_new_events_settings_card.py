"""What's new: the Event approvals card in Settings is easier to read and use (Rakesh, 16 Nov).

Revision ID: 582
Revises: 581
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "582"
down_revision = "581"
branch_labels = None
depends_on = None

VERSION = "v5.53-evsettings"
_ADMIN = (
    "The Event approvals card in Settings is easier to read. The email switch says in words whether emails are on or off, and nothing is emailed while it is off. "
    "Turning it on still asks first, and it saves by itself. People who are copied are listed by name with a remove button, or it says Nobody is copied. "
    "Each kind of request has a clear choice for how it is answered (in order, or all in any order) and an ordered list of approvers you can move up, move down or remove. "
    "Someone who has left the team shows as no longer on the team instead of a blank. If nobody is listed, any admin can decide, but nobody is asked and nobody is emailed. "
    "The order and the choices are saved together with one Save button. Nothing is sent."
)
_NOTES = {"admin": _ADMIN}
_SIMULATIONS = {"events-settings-card-layout": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Event approvals settings', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
