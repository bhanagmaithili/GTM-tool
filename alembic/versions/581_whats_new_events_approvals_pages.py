"""What's new: the Approvals pages are easier to read (Rakesh, 16 Nov).

Revision ID: 581
Revises: 580
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "581"
down_revision = "580"
branch_labels = None
depends_on = None

VERSION = "v5.52-evapprpg"
_NOTE = "The Approvals pages are easier to read. The list shows each request as a short card with its kind, event, amount, state, who asked and when, the vendor and who is still needed, and the Show filter says what it is set to. A request now opens as one column: the answer bar comes first (or says who it is waiting for), then Details, Documents, History and Notes as sections you can fold, with a bar to jump between them. A button that needs a reason, such as No go or More info, stays solid: press it without a reason and the box is highlighted for you. Nothing sends from these pages."
_NOTES = {"marketing": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"events-approvals-pages-layout": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Approvals pages', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
