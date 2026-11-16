"""What's new: approvals on the event page are shorter, decide first and history folded (Rakesh, 16 Nov).

Revision ID: 584
Revises: 583
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "584"
down_revision = "583"
branch_labels = None
depends_on = None

VERSION = "v5.51-evapprpnl"
_MARKETING = "Approvals on the event page are shorter. Each request is now a small card with what it is, the amount and where it stands, and requests still waiting come first. The buttons to answer (Go, Go with changes, No go, More info) and the reason box sit right under the request, and the history is folded behind a History button that shows how many answers there are. Answered requests fold into one line. If it is not your turn, the card says who it is waiting for instead of showing buttons you cannot use. The Ask form has labelled boxes, a currency list that always shows the chosen currency, and a message if the amount is not a number. Withdraw now asks you to confirm. Nothing sends."
_NOTES = {"marketing": _MARKETING, "admin": _MARKETING}
_SIMULATIONS = {"events-approvals-panel-layout": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Approvals on the event page', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
