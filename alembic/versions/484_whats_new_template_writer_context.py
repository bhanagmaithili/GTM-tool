"""What's new: the template writer knows what Beacon does, and says plainly what it needs (14 Nov).

Revision ID: 484
Revises: 483
Create Date: 2026-11-14

Rakesh, 14 Nov: his first ask came back "Not written: Please provide ... what Beacon helps teams do." The writer now gets the same Beacon context
as the message writer (sales library, writing rules), still nothing about any prospect, and a decline shows what is missing with a box to add it.
No schema change and no row rewritten: a What's new row only.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "484"
down_revision = "483"
branch_labels = None
depends_on = None

VERSION = "v5.16-tmpl-ctx"
_REP = (
    "Write with AI in a sequence's step editor now knows what Beacon does: it reads the Sales Library and the writing rules, the same as the writer of your "
    "messages, so you can ask for Beacon's proposition without typing it out. It is still told nothing about any prospect, so it cannot research each person; "
    "when you ask for that, it writes the rest and its note under the draft says what it left out. When it needs more to go on, it says what is missing in "
    "plain words, with a box to add it and Ask again."
)
_ADMIN = _REP + " What it quotes about Beacon comes from Sales Library (the Partnerships tab for a Partnerships sequence) and Settings > Writing rules: keep those current."
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _ADMIN}
_SIMULATIONS = {"rep-write-template-with-ai": ["ae", "sdr", "partner"], "admin-write-template-with-ai": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'The template writer knows what Beacon does', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
