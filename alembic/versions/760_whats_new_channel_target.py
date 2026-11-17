"""What's new: each channel has a Target output (Target output per channel).

Revision ID: 760
Revises: 759
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "760"
down_revision = "759"
branch_labels = None
depends_on = None

VERSION = "v5.52-mkttarget"
_NOTES = {
    "admin": "Every channel now has a Target output: how many pieces it should make per week, fortnight or month (any number), or once. Set it on the channel's row in the Control panel, or from the sequence. The channel's owner, Raghav and admins can set it. It shows on the channel row and on the sequence. Nothing is posted or sent, and no sequence changes how often it runs yet.",
    "marketing": "Every channel now has a Target output: how many pieces it should make per week, fortnight or month (any number), or once. Set it on the channel's row in the Control panel, or from the sequence. The channel's owner, Raghav and admins can set it. It shows on the channel row and on the sequence. Nothing is posted or sent, and no sequence changes how often it runs yet.",
}
_SIMULATIONS = {"marketing-channel-target": ["admin", "marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Target output', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
