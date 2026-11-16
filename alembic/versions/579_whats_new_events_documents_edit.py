"""What's new: the event Documents list and the Edit details form are easier to read and fill in (Rakesh, 16 Nov).

Revision ID: 579
Revises: 578
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "579"
down_revision = "578"
branch_labels = None
depends_on = None

VERSION = "v5.49-evdocs"
_NOTE = "On an event, the Documents list now groups files by kind with a count, and long file names and Drive links wrap instead of running off the screen. Attaching a document has labelled fields and checks that the link starts with https://, and the Remove button is now called Archive and asks you to confirm. The Edit details form is one column, so Organiser and Owner show in full. An owner who has left the team list still shows by name instead of No owner, and is only changed if you change it. Dates and the cost are checked as you type, and any error from the server shows in the form. Nothing is sent and nothing is removed."
_NOTES = {"marketing": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"events-documents-edit": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Event documents and details', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
