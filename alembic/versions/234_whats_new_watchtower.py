"""What's new for the Watchtower card in Settings → Connections (spec 42).

Revision ID: 234
Revises: 233
Create Date: 2026-11-03

One release row, so people are told at their next login. Where Watchtower downloads from is a setting an admin saves, so nothing else changes here.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "234"
down_revision = "233"
branch_labels = None
depends_on = None

VERSION = "v4.3-watchtower"
_REPS = (
    "Settings → Connections has a Watchtower card: whether it's running, which version you're on, and Download Watchtower, right on the card. "
    "When a newer version is out, My day says so, with Download."
)
_NOTES = {
    "ae": _REPS,
    "sdr": _REPS,
    "admin": _REPS + " Under LinkedIn sending, set the download's version and what's new beside its link, try the download, and make it the minimum in one click.",
}
# Set up Watchtower starts on the new card. Review and send gained Their time and Send now in the release before.
_SIMULATIONS = {"rep-watchtower": ["ae", "sdr"], "rep-review-send": ["ae", "sdr"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Watchtower in Connections', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 3), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
