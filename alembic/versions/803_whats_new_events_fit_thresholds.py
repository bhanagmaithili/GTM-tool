"""What's new: the cost per meeting limit setting (17 Nov).

Revision ID: 803
Revises: 802
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "803"
down_revision = "802"
branch_labels = None
depends_on = None

VERSION = "v5.71-evfitthresh"
_NOTE = "Settings > Events has a new card, Event fit thresholds (admins). It holds the numbers the fit check uses to turn research into a verdict: Go needs at least 15 ICP accounts with the right persona and 3 Tier 1 or active-deal accounts, and Go small needs 8 and 1 (change any of them), plus the most you will pay per expected meeting (leave it empty and the cost check says 'not set'). Saving changes no event and sends nothing; it applies to the next fit check."
_NOTES = {"admin": _NOTE}
_SIMULATIONS = {"events-fit-thresholds": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Events: fit check thresholds', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
