"""What's new: Post-event review on the Results tab (A27).

Revision ID: 679
Revises: 676
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "679"
down_revision = "676"
branch_labels = None
depends_on = None

VERSION = "v5.62-evreview"
_NOTES = {
    "marketing": "On an event's Results tab, Last edition's lessons now reads as a review: the suggestion (repeat, change or drop), what to repeat, what to stop or change, why, notes for next time, and the agent's numbers beside the CRM's own count of that edition with any difference flagged. Re-run asks again. Before the first review it says what you will get. It is a draft to read: nothing changes and nothing is sent.",
    "admin": "The events.review agent (Studio slot, off until set up in Settings) now also gets the last edition's lead funnel and logistics cost, and its answer shows on the Results tab with the CRM's own numbers beside it. The button says Agent not set up while the slot is off. Running it spends Studio tokens.",
}
_SIMULATIONS = {"events-post-event-review": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Post-event review', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
