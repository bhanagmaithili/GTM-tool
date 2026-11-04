"""What's new: a wrong number marks the phone, not the person (AEs and SDRs; Jacob's feedback, "Fix on priority", 4 Nov).

Revision ID: 276
Revises: 275
Create Date: 2026-11-04

No schema change: a What's new row only. The rule is prospects/vocabulary.py (WRONG_NUMBER, closed in Settings) and the
classic call save; putting back people it marked is gtm/tools/restore_wrong_number_dnd.py, on Rakesh's word.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "276"
down_revision = "275"
branch_labels = None
depends_on = None

VERSION = "v4.33-wrongnum"
_REP = (
    "A wrong number now marks only the phone. Log a call as Invalid Number/Wrong Number and the number is marked invalid, and My day "
    "asks you to find a new one. The person is never made DND or do not contact, and their email and LinkedIn carry on. Add the right "
    "number and the task closes. People an older wrong-number call marked do not contact are being checked, and put back once approved."
)
_NOTES = {"ae": _REP, "sdr": _REP}
_SIMULATIONS = {"rep-calling": ["ae", "sdr"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'A wrong number marks the phone, not the person', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 4), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
