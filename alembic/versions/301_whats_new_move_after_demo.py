"""What's new: My day asks an AE to move a deal whose demo was held while it's still in Demo scheduled (P1 "MEDDPICC nudges", 5 Nov).

Revision ID: 301
Revises: 298
Create Date: 2026-11-05

No schema change: a What's new row only. The ask is gtm/modules/dealcycle/views.py's _move_asks; Not yet is a preference.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "301"
down_revision = "298"
branch_labels = None
depends_on = None

VERSION = "v4.41-move-ask"
_AE = (
    "When a demo's been held and its deal is still in Demo scheduled, My day asks you to move it: \"Move Acme - Beacon to Demo done?\". "
    "Move opens the usual stage move with the MEDDPICC check Demo done asks for, as on the deal page. Not yet puts it away for that "
    "meeting, and it goes once the deal moves."
)
_NOTES = {"ae": _AE}
_SIMULATIONS = {"move-after-demo": ["ae"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Move a deal once its demo is held', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 5), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
