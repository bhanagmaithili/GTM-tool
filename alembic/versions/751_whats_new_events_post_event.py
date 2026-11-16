"""What's new: after the event: follow-up by rating, the post-event review and cost per meeting (17 Nov).

Revision ID: 751
Revises: 750
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train. Idempotent.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "751"
down_revision = "750"
branch_labels = None
depends_on = None

VERSION = "v5.73-evpost"
_NOTE = "After an event, three things changed. (1) Marketing can name a reviewed sequence for hot, warm and cold leads on the Leads tab and start them: every email still waits for a person in Review and send, and anyone the usual checks stop is listed with the reason. (2) When an event is marked Done, a review is scheduled for five days later; the readers named in the events settings get a task, the draft shows on the Results tab, and the repeat, drop or change decision is saved on the event with who and when. (3) Results shows cost per meeting in every currency, and pipeline from the event's leads. Nothing is sent."
_NOTES = {"marketing": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"events-post-event": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Events: after the event', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {
            "id": uuid.uuid4(),
            "version": VERSION,
            "at": datetime(2026, 11, 17),
            "notes": json.dumps(_NOTES),
            "ids": json.dumps(list(_SIMULATIONS)),
            "personas": json.dumps(_SIMULATIONS),
        },
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
