"""Add lead (14 Nov 2026): a What's new row for the lead inbox's Add lead button and the LinkedIn URL lead field. No table changes.

Revision ID: 509
Revises: 508
Create Date: 2026-11-14
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "509"
down_revision = "508"
branch_labels = None
depends_on = None

VERSION = "v5.23-add-lead"
_NOTES = {"admin": 'The lead inbox has an Add lead button next to Import a list: type in one lead (email and name needed; company, website, title, phone, country, LinkedIn URL and notes are optional). It lands in the inbox as Pending like any imported lead, with its source shown as Added by hand and who added it in the lead history. If that email or LinkedIn profile is already in the inbox, you are told and taken to the existing lead. Imports now pick up a LinkedIn column too.', "annie": 'The lead inbox has an Add lead button next to Import a list: type in one lead (email and name needed; company, website, title, phone, country, LinkedIn URL and notes are optional). It lands in the inbox as Pending like any imported lead, with its source shown as Added by hand and who added it in the lead history. If that email or LinkedIn profile is already in the inbox, you are told and taken to the existing lead. Imports now pick up a LinkedIn column too.'}
_SIMULATIONS = {"admin-add-lead": ["admin", "annie"]}


def upgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Add lead in the inbox', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
