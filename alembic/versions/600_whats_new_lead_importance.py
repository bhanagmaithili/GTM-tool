"""What's new: each marketing lead shows how important it looks, A, B or C (Rakesh, 16 Nov 2026).

Revision ID: 600
Revises: 599
Create Date: 2026-11-16

No schema change and no data change: a What's new row only. The number is a placeholder: Build re-parents it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "600"
down_revision = "599"
branch_labels = None
depends_on = None

VERSION = "v5.38-importance"
_ALL = "Each lead in Marketing inbound now shows how important it looks: a badge with the word, A (red), B (amber) or C (grey), and the qualifier's reason. Sort by Importance puts A leads first; the Importance filter shows only A, B, C or leads without one. The chat post for a new lead carries the importance and the reason. Leads qualified before this show no importance."
_PARTNER = "Marketing inbound in Partnerships shows how important each partnership lead looks: a badge with the word, A (red), B (amber) or C (grey), and the qualifier's reason. Sort by Importance and the Importance filter work here too. The arrival chat post carries it. Partner leads often show C because the qualifier's tier is meant for customers: read the reason, not only the letter."
_NOTES = {"admin": _ALL, "annie": _ALL, "sdr": _ALL, "ae": _ALL, "partner": _PARTNER}
_SIMULATIONS = {"admin-lead-importance": ["admin"], "annie-lead-importance": ["annie"], "rep-lead-importance": ["sdr", "ae"], "partner-lead-importance": ["partner"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Lead importance', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
