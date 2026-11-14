"""What's new: Partnerships: Signed, late meetings, next stage and add to sequence (14 Nov).

Revision ID: 535
Revises: 534
Create Date: 2026-11-14

Partner stage moves are stage-aware (Deal won on Signed, the red meeting date, the suggested next stage after a held meeting), partner accounts get Add to sequence, and a partner account needs a Partnerships SDR when it is assigned.
A What's new row only: no schema change and no data is rewritten. The placeholder number is renumbered by Deploy on landing.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "535"
down_revision = "534"
branch_labels = None
depends_on = None

VERSION = "v5.25-p-moves"
_REP = (
    "Moving a partner deal to Signed asks what happened and offers Deal won, as Closed won does in Sales. A meeting date that has gone by while the deal is still in Meeting scheduled shows in red. "
    "On a held meeting's page, Next moves suggests Meeting done. On Partnerships accounts, tick accounts and Add to sequence to put their people in a sequence, leaving out anyone already in one."
)
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _REP + "When you assign a partner account it needs an SDR as well as an AE: pick one on the row (Assign SDR) or set the default partner SDR in Settings, which must be someone who works in Partnerships. Without one the row stays in the backlog and says why."}
_SIMULATIONS = {"partner-stage-moves": ["partner"], "partner-accounts-add-to-sequence": ["partner"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, :title, CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "title": "Partnerships: Signed, late meetings, next stage and add to sequence", "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
