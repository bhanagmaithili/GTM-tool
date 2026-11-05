"""What's new: merging accounts keeps the marketing details (admins; Rakesh, 5 Nov: "You can fill them if the winner has none").

Revision ID: 310
Revises: 309
Create Date: 2026-11-05

No schema change: a What's new row only. The rule is app/services/company_lifecycle.py (_keep_marketing in merge_companies).
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "310"
down_revision = "309"
branch_labels = None
depends_on = None

VERSION = "v4.38-mergemkt"
_ADMIN = (
    "Merging two accounts now keeps the marketing channel, marketing AE and SDR, and the Marketing Inbound mark from the one merged "
    "away when the account you keep has none; a marketing-only account merged into a sales one makes it shared."
)
_NOTES = {"admin": _ADMIN}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Merges keep marketing details', CAST(:notes AS jsonb), CAST('[]' AS jsonb), CAST('{}' AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 5), "notes": json.dumps(_NOTES)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
