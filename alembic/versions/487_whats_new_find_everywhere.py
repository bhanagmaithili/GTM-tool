"""What's new: Find their LinkedIn on every card without an address (14 Nov).

Revision ID: 487
Revises: 485
Create Date: 2026-11-14

Rakesh, 14 Nov: Find their LinkedIn shows wherever a LinkedIn step has no address (row and card, any group), a found page stays until the rep answers (Accept, Reject, Could not find them), and the daily caps are gone.
A What's new row only: no schema change and no data is rewritten. The placeholder number is renumbered by Build on landing.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "487"
down_revision = "485"
branch_labels = None
depends_on = None

VERSION = "v5.18-findall"
_REP = (
    "Find their LinkedIn now shows on every LinkedIn step whose person has no address: on the row, without opening the card, and in the card beside the box to paste it, "
    "whether the step is due today, overdue or later. Approve and open link waits until there is an address. The page it finds stays with that person on every card of theirs "
    "until you answer: Accept saves it (it never replaces an address they have), Reject asks for the right address or Could not find them, which the CRM remembers. "
    "There is no daily limit on finds."
)
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP}
_SIMULATIONS = {"rep-find-everywhere": ["ae", "sdr", "partner"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, :title, CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "title": "Find their LinkedIn on every card without an address", "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
