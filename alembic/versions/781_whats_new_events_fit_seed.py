"""What's new: researched companies seed the event's account list on Qualified (17 Nov).

Revision ID: 781
Revises: 780
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train. Idempotent.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "781"
down_revision = "780"
branch_labels = None
depends_on = None

VERSION = "v5.80-evfitseed"
_NOTE = "When an event moves to Qualified, the companies the fit research found are added to its account list as 'From fit research', waiting in To review (nothing is approved for you). Each row shows why it is there: how strong the evidence is, the titles found, the source link, and the ICP and persona verdicts. A company is tied to an existing account only when its website matches one; no account is ever created, a company already on the list is skipped, and events that were already Qualified or later are left as they are. Nothing is sent."
_NOTES = {"marketing": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"events-fit-seed": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Events: researched companies seed the account list', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {
            "id": uuid.uuid4(),
            "version": VERSION,
            "at": datetime(2026, 11, 17),
            "notes": json.dumps(_NOTES),
            "ids": json.dumps(list(_SIMULATIONS)),
            "personas": json.dumps(_SIMULATIONS),
        },
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
