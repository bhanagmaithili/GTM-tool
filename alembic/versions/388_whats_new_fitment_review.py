"""What's new: accounts you paused or held leave Review & send once Annie approves (10 Nov).

Revision ID: 388
Revises: 387
Create Date: 2026-11-10

No schema change: a What's new row only. Number from Deploy's file.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "388"
down_revision = "387"
branch_labels = None
depends_on = None

VERSION = "v4.73-fitreview"
_NOTE = "When you pause or hold a whole account, it now waits at the bottom of Review & send under Waiting for Fitment Review while Annie looks at it. It isn't counted in the bar at the top, and there is nothing for you to do. Once she approves it, it leaves Review & send altogether: there is no Paused or Account holds entry for it any more. If she sends it back, the campaign comes back to you as before. Pausing a single campaign still shows under Paused, now at the bottom just above it, with its Resume button."
_ADMIN = _NOTE + " When you approve a whole-account pause in Pauses to review, a box (ticked) also marks the account Not a fit: its people are rejected with the rep's reason, an account with a live deal is left alone, and you can undo it. Untick it when the pause is for another reason, such as an acquisition."
_NOTES = {"ae": _NOTE + " Once she approves, the account is also marked Not a fit.", "sdr": _NOTE + " Once she approves, the account is also marked Not a fit.", "partner": _NOTE, "admin": _ADMIN}
_SIMULATIONS = {"rep-fitment-review": ["ae", "sdr", "partner", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Accounts waiting for Annie, then gone', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 10), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
