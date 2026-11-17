"""What's new: Events: sequence merge fields (18 Nov).

Revision ID: 865
Revises: 864
Create Date: 2026-11-18

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train. Idempotent.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "865"
down_revision = "864"
branch_labels = None
depends_on = None

VERSION = "v5.83-evmerge"
_NOTE = 'Sequences started from an event can use {{event_name}}, {{event_dates}}, {{event_stand}}, {{event_pass_offer}}, {{last_touch}} and {{deal_topic}}. Set the stand and the pass offer under Edit details on the event. Publishing a Marketing sequence is blocked while a [bracketed placeholder] is left in its copy. Nothing is sent.'
_NOTES = {"marketing": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"events-merge-fields": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, :title, CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {
            "id": uuid.uuid4(),
            "version": VERSION,
            "at": datetime(2026, 11, 18),
            "title": 'Events: sequence merge fields',
            "notes": json.dumps(_NOTES),
            "ids": json.dumps(list(_SIMULATIONS)),
            "personas": json.dumps(_SIMULATIONS),
        },
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
