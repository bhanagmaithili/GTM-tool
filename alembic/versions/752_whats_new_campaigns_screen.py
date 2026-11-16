"""What's new: the Campaigns screen (audience, program, ad platform, Ad copy approved, the draft and budget steps).

Revision ID: 752
Revises: 751
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "752"
down_revision = "751"
branch_labels = None
depends_on = None

VERSION = "v5.82-mktcamp"
_NOTES = {
    "marketing": "Marketing now has a Campaigns page. Each campaign shows its audience (source, rule, size), program, ad platform and account, and how many of its Ad copy pieces are approved. Refresh status reads the campaign's status (draft, paused or active) back from the platform. Create as draft only appears when an admin has switched it on, and says in plain words what is still missing; it makes a draft only and a person makes it live. A budget change waits for a person other than the one who asked to confirm it. Nothing is sent or spent from this page.",
}
_SIMULATIONS = {"marketing-campaigns-screen": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Campaigns page', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
