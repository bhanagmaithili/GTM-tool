"""What's new: promotion items open a Review and send piece (17 Nov).

Revision ID: 837
Revises: 836
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train. Idempotent.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "837"
down_revision = "836"
branch_labels = None
depends_on = None

VERSION = "v5.99-evpromo"
_NOTE = "On an event's Logistics tab, each promotion item (post, ad, email, landing page) now has an Open in Review and send button. It makes a draft piece with the event's name and links it to the item, so it goes through the same review, approval order and Mark as posted as any marketing piece. The item then shows where the piece stands (draft, in review, approved, posted). Nothing is published or sent."
_NOTES = {"marketing": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"events-promotion-piece": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Event promotion: open it in Review and send', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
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
