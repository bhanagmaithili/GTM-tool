"""What's new: any rep fixes a prospect's phone, email and LinkedIn (Rakesh, 5 Nov).

Revision ID: 294
Revises: 293
Create Date: 2026-11-05

No schema change: a What's new row only. The rule is prospects/service.py (may_edit_contact), the admin view
prospects/contact_edits.py, and Edit details on the call screen and the Review & send call card.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "294"
down_revision = "293"
branch_labels = None
depends_on = None

VERSION = "v4.36-contacts"
_REP = (
    "You can now fix any prospect's phone, email or LinkedIn on their page, not only your own: click it, change it, save. From a "
    "call, Edit details opens their page in a new tab so the call stays put. A new number clears its wrong-number mark and a new "
    "email clears a bounce. Every change is kept with who made it and the old and new value."
)
_ADMIN = "Settings, Contact edits: every change reps made to prospects' phone, email and LinkedIn, newest first, to review in bulk."
_NOTES = {"ae": _REP, "sdr": _REP, "admin": _ADMIN}
_SIMULATIONS = {"rep-edit-contact-details": ["ae", "sdr"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Fix a prospect''s phone, email or LinkedIn', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 5), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
