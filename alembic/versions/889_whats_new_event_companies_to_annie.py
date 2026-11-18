"""What's new: an event's new companies go to the review queue (18 Nov).

Revision ID: 889
Revises: 888
Create Date: 2026-11-18

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train. Idempotent.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "889"
down_revision = "888"
branch_labels = None
depends_on = None

VERSION = "v5.100-evcoannie"
_BASE = "On an event's Accounts tab, Send to review (was Make accounts) puts the companies no account matches in the sourcing review queue, tagged Event: <name>. It no longer makes accounts or moves the lead rotation: the reviewer gives the final approval, then the account is made and the normal Account Backlog flow starts. Nothing is sent."
_NOTES = {
    "ae": _BASE + " Admins press it; you only see the button if an admin has granted it to you.",
    "sdr": _BASE + " Admins press it; you only see the button if an admin has granted it to you.",
    "admin": _BASE + " Admins press it too, with the same rule. Approving the row is the review in Account Sourcing.",
    "annie": _BASE + " These rows wait in your Account Sourcing queue with an Event tag. Approve makes the account and moves it to the Account Backlog, where you assign the AE and SDR.",
    "partner": _BASE + " For a Partnerships event the rows go to the Partner sourcing queue as pending review, for the partner reviewer.",
}
_SIMULATIONS = {"events-send-to-review": ["ae", "sdr", "admin"], "events-review-event-companies": ["annie", "admin", "partner"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Event companies go to Annie', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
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
