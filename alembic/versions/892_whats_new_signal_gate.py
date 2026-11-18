"""What's new: a strong marketing signal asks for follow-up only on Tier 1 and open-deal accounts (18 Nov, C32-3).

Revision ID: 892
Revises: 891
Create Date: 2026-11-18

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train. Idempotent.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "892"
down_revision = "891"
branch_labels = None
depends_on = None

VERSION = "v5.99-signalgate"
_NOTE = "A strong marketing signal (for example a demo form or a visit to a high-intent page) now asks for follow-up only on Tier 1 accounts and accounts with a deal in progress. Every other account still shows the signal on its timeline, so nothing is lost. The Partnerships side works as before."
_NOTES = {"ae": _NOTE, "sdr": _NOTE, "admin": _NOTE + " The gate follows the account's ABM tier and its deal stage; no new switch."}
_SIMULATIONS = {"sales-marketing-signals-follow-up": ["ae", "sdr", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Who gets a marketing signal follow-up', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 18), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
