"""The What's new note for the new My day.

Revision ID: 217
Revises: 216
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "217"
down_revision = "216"
branch_labels = None
depends_on = None

VERSION = "v3.8-my-day"
_NOTES = {
    "ae": "My day is now one ranked list of what needs you, with your next meeting on top. Follow-ups collapse into one row with the names on it, and briefs open beside the list. Your plan replaces the call targets.",
    "sdr": "My day is now one ranked list: drafts to approve, replies to decide, then calls and steps. Your points and how you're pacing sit beside it, and AE deal rows are gone.",
    "admin": "My day is now one ranked list of what needs you, with your next meeting on top. The Head of Sales and CEO get four team numbers, an SDR rollup and Ask for update above their own list.",
    "annie": "My day now leads with your review work: Account Research by motion, backlog, agency and older accounts, and prospects waiting for review.",
}
_SIMULATIONS = {
    "my-day-home": ["ae", "sdr", "admin", "annie"],
    "my-day-reviewer": ["annie", "admin"],
    "rep-dashboard-intent": ["ae", "sdr"],
    "deal-missing-notes": ["ae"],
    "deal-brief-and-intro": ["ae", "sdr"],
    "deal-keep-moving": ["ae"],
}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'The new My day', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 2), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
