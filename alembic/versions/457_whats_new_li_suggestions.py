"""What's new: LinkedIn people to confirm in Review & send, Sales Navigator address badge (13 Nov).

Revision ID: 457
Revises: 456
Create Date: 2026-11-13

No schema change: a What's new row only. 457/456 are placeholders; Build renumbers.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "457"
down_revision = "456"
branch_labels = None
depends_on = None

VERSION = "v5.00-lisugg"
_REP = "Two LinkedIn changes in Review & send. At the top you now see LinkedIn people to confirm: when Watchtower saw someone on LinkedIn who may be one of your prospects and the CRM could not be sure, it asks Is this them? with Yes and No right there, showing a first name, a last initial and the company. It disappears when you have none. And a LinkedIn step whose stored address is a Sales Navigator page now says Sales Navigator address: open their profile once to link it; open their normal LinkedIn profile once and Watchtower links the two."
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP}
_SIMULATIONS = {"rep-linkedin-suggestions": ["ae", "sdr", "partner"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'LinkedIn people to confirm, and Sales Navigator addresses', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 13), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
