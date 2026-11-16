"""What's new: Marketing content sequences, the agent step (S2).

Revision ID: 676
Revises: 675
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "676"
down_revision = "675"
branch_labels = None
depends_on = None

VERSION = "v5.44-mktagent"
_NOTES = {
    "marketing": "A Draft step in a sequence can now be drafted by the Studio content agent instead of by hand. When the theme is in, the draft lands in Review & send for the approver to check; after approval the agent packages it. Nothing is posted or sent. While the switch is off, the Draft step stays a task for a person, and says so.",
    "admin": "Sequences has a new switch, Agent drafting, off until you turn it on: each agent draft is a Studio run and spends tokens. It also needs the two Studio slots (Marketing content pipeline and Content sequence run) switched on in Settings. Results only ever land as pieces in Review & send.",
}
_SIMULATIONS = {"marketing-sequence-agent": ["marketing"], "admin-sequence-agent-switch": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Agent drafting', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
