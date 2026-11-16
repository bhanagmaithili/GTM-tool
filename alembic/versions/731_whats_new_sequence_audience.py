"""What's new: a sequence can say who its content is for and which marketing motion it serves.

Revision ID: 731
Revises: 730
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "731"
down_revision = "730"
branch_labels = None
depends_on = None

VERSION = "v5.52-mktbrief"
_NOTES = {
    "marketing": "On a sequence you can now write who the content is for (Audience) and its marketing motion, for example \"B - SI partner leads\". The Brief agent uses your words instead of its default audience and \"unknown\". Leave them empty and nothing changes. Changing them on an approved sequence needs approving again. Nothing is sent.",
}
_SIMULATIONS = {"marketing-sequence-audience-motion": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Audience, motion', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
