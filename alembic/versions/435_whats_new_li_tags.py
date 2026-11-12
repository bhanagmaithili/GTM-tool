"""What's new: every LinkedIn step carries an honest Watchtower tag (12 Nov).

Revision ID: 435
Revises: 434
Create Date: 2026-11-12

No schema change: a What's new row only. Number and parent from CRM Agent.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "435"
down_revision = "434"
branch_labels = None
depends_on = None

VERSION = "v4.93-litags"
_REP = "Every LinkedIn step now carries one honest tag about Watchtower. Watchtower confirmed with a time: Watchtower saw it sent on LinkedIn. Waiting for Watchtower to confirm: you opened it (or pressed Mark sent) and Watchtower has not confirmed it yet; it stays on Review & send until it does. Done on the rep's word: Watchtower never confirmed it, and it counts as done because the rep said so (for example after 48 hours, or when you pressed I did this on LinkedIn); hover the tag to see why. Marked sent by the rep: you marked it sent by hand and Watchtower did not confirm it. You see the tag on Review & send, Sent today, My day and the person's timeline."
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _REP}
_SIMULATIONS = {"rep-linkedin-tags": ["ae", "sdr", "partner", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'LinkedIn steps carry an honest Watchtower tag', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
