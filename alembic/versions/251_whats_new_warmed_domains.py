"""What's new for already warmed domains (spec 49.8).

Revision ID: 251
Revises: 250
Create Date: 2026-11-03

One release row for admins, a note and no simulation, as it's a setting. The setting's default lives in the code
(DEFAULT_OUTREACH), so nothing in the data changes here, and inboxes already connected stay as they are.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "251"
down_revision = "250"
branch_labels = None
depends_on = None

VERSION = "v4.21-warmed"
_NOTES = {
    "admin": (
        "Settings > Outreach has Already warmed domains, set to beaconli.com and beaconli.co. A new outreach inbox on one of them "
        "starts sending at once, with warm-up waived, and still climbs the ramp to the daily cap. An inbox on any other domain warms "
        "up as before, and you can still waive warm-up by hand. Inboxes already connected don't change."
    ),
}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Already warmed domains', CAST(:notes AS jsonb), '[]'::jsonb, '{}'::jsonb, false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 3), "notes": json.dumps(_NOTES)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
