"""What's new: Account Research's Ignored tab, every ignored or set-aside account across the motions, with Un-ignore (Annie's card, P1 5 Nov).

Revision ID: 299
Revises: 298
Create Date: 2026-11-06

No schema change: a What's new row only. The view is sourcing/ignored.py.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "299"
down_revision = "298"
branch_labels = None
depends_on = None

VERSION = "v4.41-ignored"
_NOTE = (
    "Account Research has an Ignored tab next to the motions. It lists every account ignored or set aside, across M1, M2 and M4, "
    "the 5 Nov cleanup included: who did it, when, why, the date it comes back by itself, and the latest note. Filter by motion, "
    "reason or when it comes back. Un-ignore (one, or several selected) puts it back in its motion's queue for a fresh review; the "
    "account's thread notes who did it, and any revisit task for it closes."
)
_NOTES = {"annie": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"annie-ignored-view": ["annie", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Ignored accounts, to look at again', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 6), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
