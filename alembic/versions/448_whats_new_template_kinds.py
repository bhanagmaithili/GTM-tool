"""What's new: My templates lists every deal-cycle email and document by stage, with a search (12 Nov).

Revision ID: 448
Revises: 446
Create Date: 2026-11-12

Rakesh's feedback on My templates: the deal-cycle kinds were hard to find, and it should say that campaign steps live in Sequences.
No schema change: a What's new row only. Number taken as the next after main's head (444); Build renumbers if taken.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "448"
down_revision = "446"
branch_labels = None
depends_on = None

VERSION = "v5.01-deal-kinds"
_REP = (
    "My templates in Settings, Sales Library now lists what you send through a deal by stage: before the meeting, after a meeting (the follow-up and minutes, MOM), "
    "the documents you send (one-pager, technical and security answers, ROI numbers, before and after, pilot proposal), and your replies. "
    "There is a search box for the kind, what it is for, and your own words. Campaign step templates are in Sequences, in your own campaign; the tab links there."
)
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _REP}
_SIMULATIONS = {"rep-my-templates-deal-kinds": ["ae", "sdr", "partner"], "admin-my-templates-deal-kinds": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, :title, CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "title": "My templates: every deal email by stage, with search", "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
