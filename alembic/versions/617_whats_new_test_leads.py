"""What's new: Add a lead takes a type, an asset and an email alone; test leads run the whole flow (16 Nov 2026).

Revision ID: 617
Revises: 616
Create Date: 2026-11-16

No schema change: a What's new row only (admin; every switch it mentions is OFF). The number is a placeholder until Build renumbers it onto its train.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "617"
down_revision = "616"
branch_labels = None
depends_on = None

VERSION = "v5.41-testleads"
_ADMIN = "Add a lead (Marketing inbound) now has a Type of lead (demo request, contact sales, partnership, content download) and an Asset, and takes an email alone, as a content download does. A lead from an internal address (a test) now runs the whole flow: qualification, SDR and sequence, labelled TEST, listed only under Tests, left out of every count, and nothing for it is ever sent outside. Lead automation now names marketing.qualify as the lead qualifier."
_NOTES = {"admin": _ADMIN}
_SIMULATIONS = {"admin-test-leads-add-lead": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Add lead and test leads', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
