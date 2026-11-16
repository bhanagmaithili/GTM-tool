"""What's new: action items on the Control panel carry a type, a source and a status (Rakesh, 16 Nov).

Revision ID: 710
Revises: 709
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "710"
down_revision = "709"
branch_labels = None
depends_on = None

VERSION = "v5.77-ctrlfeeds"
_NOTES = {
    "admin": "The How it feeds tab on the Control panel can now be edited by marketing admins without a release: each block has an Edit button, and the In the CRM today column can be kept current. Who owns what shows each person's channels and open action items live. A channel can also point at another motion: the Events channel on Be there now shows the number of upcoming events, the next one and how far the checklist is, with a link to the Events tab, and its See Events tab state counts as Running. Nothing is sent from here.",
    "marketing": "How it feeds and the Events pointer are on the Control panel, for marketing admins. Your own pages are unchanged.",
}
_SIMULATIONS = {"marketing-control-panel-feeds": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Control panel How it feeds and Events pointer', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
