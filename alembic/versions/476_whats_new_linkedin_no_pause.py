"""What's new: LinkedIn never pauses anyone (14 Nov).

Revision ID: 476
Revises: 475
Create Date: 2026-11-14

Rakesh, 14 Nov: no LinkedIn pause for anyone, ever. A What's new row only: no schema change, no row rewritten. The two LinkedIn pause and resume
notification rules stay in the database until Data's dry run and Rakesh's word; the code no longer fires them.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "476"
down_revision = "475"
branch_labels = None
depends_on = None

VERSION = "v5.17-nopause"
_REP = "LinkedIn never pauses your steps, and you no longer get paused or resumed messages about LinkedIn."
_ADMIN = (
    "Settings, Agents and Workflows has no Paused badge or End pause button. LinkedIn warnings are listed as information, for admins only, "
    "in Settings, Health. The LinkedIn pause and resume notification rules no longer fire."
)
_NOTES = {"ae": _REP, "sdr": _REP, "admin": _ADMIN}
_SIMULATIONS = {"rep-linkedin-no-pause": ["ae", "sdr"], "admin-linkedin-no-pause": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, :title, CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "title": "LinkedIn never pauses anyone", "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
