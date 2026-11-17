"""What's new: audit assurance (17 Nov 2026).

Revision ID: 775
Revises: 774
Create Date: 2026-11-17

No data change: a What's new row only. Placeholder number: Build re-parents it onto its train. Idempotent.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "775"
down_revision = "774"
branch_labels = None
depends_on = None

VERSION = "v5.77-assurance"
_NOTES = {
    "admin": "Control panel, Overview: a new Assurance card shows every audit that ran this week, when, what it found (new, still open, fixed), by severity, and whether things are better than last week. An audit that did not run when it should, or failed twice in a row, becomes an action item for its owner. A serious claims or website finding about a page blocks it from showing Staged - ready to go live until it is fixed or dismissed with a reason. Channels now show how many audit findings are open. Audits stay off until you switch each on; nothing is sent.",
}
_SIMULATIONS = {"marketing-audit-assurance": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Audit assurance', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
