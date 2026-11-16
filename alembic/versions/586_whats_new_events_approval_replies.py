"""What's new: replies to approval emails can be added to the request as notes (Rakesh, 16 Nov).

Revision ID: 586
Revises: 585
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "586"
down_revision = "585"
branch_labels = None
depends_on = None

VERSION = "v5.57-evreplies"
_NOTE = "When an admin switches it on in Settings, a reply to an approval email can be added to the request as a note, shown in its history as Note by email from the person's name. Only the new text of the reply is kept, and only from the approvers, the person who asked, and people copied on the emails. A reply never approves or rejects anything: approving is only a button on the request page. It is off until an admin switches it on, and an admin can try it on a pasted sample first. Nothing is sent."
_NOTES = {"marketing": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"events-approval-replies": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Email replies as notes', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
