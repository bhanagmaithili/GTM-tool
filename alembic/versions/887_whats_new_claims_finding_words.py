"""What's new: a claims finding says what the page said and the wording to use (18 Nov).

Revision ID: 887
Revises: 886
Create Date: 2026-11-18

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train. Idempotent.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "887"
down_revision = "886"
branch_labels = None
depends_on = None

VERSION = "v5.99-claimfind"
_BASE = "In the Control panel, under Audits, a finding from the claims audit now shows what the page said (the quote), what is wrong with it in plain words, which customer it is about and the approved wording to use instead. Nothing is sent or changed by looking; Dismiss works as before."
_NOTES = {
    "admin": _BASE,
}
_SIMULATIONS = {"admin-claims-finding-words": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Claims findings say what to change', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {
            "id": uuid.uuid4(),
            "version": VERSION,
            "at": datetime(2026, 11, 18),
            "notes": json.dumps(_NOTES),
            "ids": json.dumps(list(_SIMULATIONS)),
            "personas": json.dumps(_SIMULATIONS),
        },
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
