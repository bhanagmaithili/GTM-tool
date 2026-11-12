"""What's new: the CRM page and Watchtower close the loop on LinkedIn steps (12 Nov).

Revision ID: 437
Revises: 436
Create Date: 2026-11-12

No schema change: a What's new row only. Number and parent from CRM Agent.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "437"
down_revision = "436"
branch_labels = None
depends_on = None

VERSION = "v4.94-loop"
_REP = "Watchtower can now tell the CRM page it is running, and the page can tell Watchtower which LinkedIn step you are about to do. When you press Open link, Approve and open link or Mark sent, the card shows a short line with three ticks. CRM to Watchtower: Watchtower in your browser received the step. Watchtower saw it: Watchtower saw you send it on LinkedIn. CRM confirmed: the CRM confirmed that exact step. The first tick that is not done is shown in the warning colour with the plain reason, for example Watchtower did not answer, Watchtower has not seen it yet, or expired: not seen in 24 h (72 h for a message). Nothing changes for you until Watchtower 0.4.9 or later is installed: the page only expects when Watchtower reports 0.4.9 or later, and everything else works exactly as before, including Mark sent."
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _REP}
_SIMULATIONS = {"rep-linkedin-loop": ["ae", "sdr", "partner", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'LinkedIn steps are checked end to end by Watchtower', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
