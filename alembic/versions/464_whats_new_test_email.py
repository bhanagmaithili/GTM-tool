"""What's new: Send test email from a sequence's preview (13 Nov).

Revision ID: 464
Revises: 463
Create Date: 2026-11-13

Rakesh, 13 Nov: "add 'Send test email': it sends the email, as written for that prospect, to the logged-in rep's own email, never to the
prospect. This is to enable A/B testing." Approved as part B. No schema change: a What's new row only. Revises 463 (the real preview).
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "464"
down_revision = "463"
branch_labels = None
depends_on = None

VERSION = "v5.11-test-email"
_REP = (
    "In a sequence's Preview, with a real prospect picked, an email step now has Send test email. It sends that email, as it reads for that prospect, "
    "to your own address only: nothing goes to the prospect, and it is not on their timeline or counted anywhere. It goes from your own email unless you "
    "choose one of your outreach inboxes. A step with an A and a B version sends both, marked Test A and Test B."
)
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _REP}
_SIMULATIONS = {"rep-preview-test-email": ["ae", "sdr", "partner"], "admin-preview-test-email": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, :title, CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 13), "title": "Send test email from a sequence preview", "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
