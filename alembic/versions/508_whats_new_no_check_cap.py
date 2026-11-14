"""What's new: email checks have no daily limit, and Validate flagged emails checks everyone flagged (Rakesh, 14 Nov).

Revision ID: 508
Revises: 507
Create Date: 2026-11-15

No schema change: a What's new row only. The old "Email checks a day, per rep" value may stay in the stored settings; nothing reads it.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "508"
down_revision = "507"
branch_labels = None
depends_on = None

VERSION = "v5.20-no-cap"
_REP = "Email checks have no daily limit. Validate email on a card always works, and Validate flagged emails on a campaign's People tab now checks everyone flagged in one press instead of stopping at 50. They go 50 at a time a few minutes apart, and the People tab shows how far it is (Checked 120 of 310). Each check is still one MoltSets lookup."
_NOTES = {"ae": _REP, "sdr": _REP, "admin": _REP + " The setting Email checks a day, per rep is gone from Settings, Outreach, Sending. Lookups are still counted where they were before."}
_SIMULATIONS = {"rep-no-email-check-cap": ["ae", "sdr"], "admin-no-email-check-cap": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Email checks have no daily limit', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 15), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
