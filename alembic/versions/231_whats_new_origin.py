"""What's new for event and marketing leads showing in Prospects.

Revision ID: 231
Revises: 230
Create Date: 2026-11-02

One release row, so people are told at their next login. The change itself is who the lists show, so nothing else changes here.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "231"
down_revision = "230"
branch_labels = None
depends_on = None

VERSION = "v4.3-origin"
_REPS = "Your event and marketing leads now show in Prospects and in search as soon as they have an SDR or an AE, with a tag saying where they came from. Mine includes the ones assigned to you, so your list may be longer. Origin, beside the AE and SDR filters, shows Sales, Marketing or All, and Marketing narrows to a channel or an event."
_NOTES = {
    "ae": _REPS,
    "sdr": _REPS,
    "admin": _REPS,
    "annie": "A marketing lead with an SDR or an AE now also shows in the sales team's lists and search. Marketing leads still shows every one of them, assigned or not, and a lead with nobody assigned stays out of the sales lists until someone is.",
}
_SIMULATIONS = {"prospects-origin": ["ae", "sdr", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Event and marketing leads in Prospects', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 3), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
