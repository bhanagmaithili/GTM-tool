"""What's new: finance titles, and people on deleted or merged accounts, are never in a campaign or sent anything (Rakesh, 5 Nov).

Revision ID: 300
Revises: 298
Create Date: 2026-11-05

No schema change: a What's new row only.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "300"
down_revision = "298"
branch_labels = None
depends_on = None

VERSION = "v4.41-no-cfo"
_RULE = (
    "Finance titles aren't targeted. Nobody with one, such as CFO or VP Finance, can be added to a campaign, one at a time, "
    "with everyone at an account or automatically, and there's no Override. A step already written for one is held in Needs you "
    "and never sent, email or LinkedIn. A title that also names another job, such as Chief Operating & Financial Officer, isn't blocked for now. "
    "The same goes for anyone whose account was deleted or merged into another: they can't be added, nothing is sent to them, and their "
    "steps and tasks no longer show on My day, Review & send or Sequences."
)
_NOTES = {"ae": _RULE, "sdr": _RULE, "admin": _RULE + " Admins can't override it either."}
_SIMULATIONS = {"rep-no-finance-titles": ["ae", "sdr"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'No finance titles or deleted accounts in campaigns', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 5), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
