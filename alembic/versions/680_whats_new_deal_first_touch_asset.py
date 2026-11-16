"""What's new: the deal record shows the first-touch marketing asset (16 Nov).

Revision ID: 680
Revises: 679
Create Date: 2026-11-16

No schema change: a What's new row only. Provisional number; Build renumbers it.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "680"
down_revision = "679"
branch_labels = None
depends_on = None

VERSION = "v5.64-dealasset"
_NOTES = {
    "admin": "A deal's Marketing section now shows the First-touch asset: the content (post, page, PDF) the deal's first marketing touch came through, by its title when it is in the asset register, else by the key it carried. It is read-only and appears only on deals that have one.",
    "ae": "A deal's Marketing section now shows the First-touch asset, the piece of content the deal first came in through, when there is one. It is read-only."
}
_SIMULATIONS = {"admin-deal-first-touch-asset": ["admin"], "ae-deal-first-touch-asset": ["ae"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'First-touch asset on the deal', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
