"""An AE and an SDR can each have the same prospect in a campaign (Rakesh, 6 Nov): one open enrollment per prospect and sender, not per prospect. And its What's new.

Revision ID: 339
Revises: 338
Create Date: 2026-11-06

The unique index from migration 192 allowed one open (active, paused or queued) enrollment per contact. It now allows one per contact and sender, so
nothing else about a campaign changes: a reply, a do not contact or a bounce still ends every open enrollment of the person.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "339"
down_revision = "338"
branch_labels = None
depends_on = None

VERSION = "v4.53-two-reps"
_REP = (
    "An AE and an SDR can each have the same prospect in their own campaign: a prospect already in someone else's campaign can still be added to yours, "
    "and only your own campaign with them stops you. A reply or a do not contact still stops both."
)
_NOTES = {"ae": _REP, "sdr": _REP}
_SIMULATIONS = {"rep-two-reps": ["ae", "sdr"]}
_OPEN = "status IN ('active', 'paused', 'queued')"
_NOBODY = "'00000000-0000-0000-0000-000000000000'::uuid"


def upgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_enrollments_one_active_per_contact")
    op.execute(f"CREATE UNIQUE INDEX ix_enrollments_one_open_per_contact_sender ON enrollments (contact_id, COALESCE(sender_id, {_NOBODY})) WHERE {_OPEN}")
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Two reps, one prospect', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 6), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    # One open enrollment per prospect again: where two reps have them, the older one is taken out first, so the index can be rebuilt.
    op.execute(
        f"UPDATE enrollments e SET status = 'stopped', stop_reason = 'removed', stopped_at = now() WHERE e.{_OPEN} AND EXISTS ("
        f"SELECT 1 FROM enrollments o WHERE o.contact_id = e.contact_id AND o.{_OPEN} AND o.id <> e.id AND (o.enrolled_at, o.id) > (e.enrolled_at, e.id))"
    )
    op.execute("DROP INDEX IF EXISTS ix_enrollments_one_open_per_contact_sender")
    op.execute(f"CREATE UNIQUE INDEX ix_enrollments_one_active_per_contact ON enrollments (contact_id) WHERE {_OPEN}")
