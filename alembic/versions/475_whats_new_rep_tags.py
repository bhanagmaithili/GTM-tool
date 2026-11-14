"""What's new: rep tags on accounts and people (14 Nov).

Revision ID: 475
Revises: 474
Create Date: 2026-11-14

No schema change: a What's new row only. 474 (the tag tables) is a placeholder; Build renumbers in landing order.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "475"
down_revision = "474"
branch_labels = None
depends_on = None

VERSION = "v5.20-rep-tags"
_NOTE = "You can put your own tags on accounts and on people. Select accounts or prospects and use Tag, or use Tag on an account or a prospect page. A tag on an account is on everyone there, including people added later; the x on a person's tag takes it off just them. Tags are private to you unless you switch on Share with the team. Filters by tag come next."
_NOTES = {"ae": _NOTE, "sdr": _NOTE, "partner": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"rep-rep-tags": ["ae", "sdr", "partner"], "admin-rep-tags": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Tag accounts and people', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
