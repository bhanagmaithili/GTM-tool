"""What's new: the Results tab on an event (16 Nov, Events E5).

Revision ID: 629
Revises: 628
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "629"
down_revision = "628"
branch_labels = None
depends_on = None

VERSION = "v5.58-evresults"
_NOTE = (
    "Every event page now has a Results tab. Set the event's goals (meetings, demos, pipeline and cost, each with its own currency) and see what really happened beside them: "
    "meetings held at the event, demos, leads by rating and by how they ended, deals made from leads with their amounts, and spend. Nothing is counted twice: a meeting that "
    "also became a demo is one meeting and one demo, and a spend line linked to an approval request is that request's money, not extra. Money stays in its own currency and is never "
    "added across currencies; cost per meeting shows only when all the cost is in one currency. Replies and meetings are listed by account group. Scans of companies that are not in the CRM are "
    "listed with a note to ask Sourcing or an AE to add them (nothing is created for you). People who manage events set goals; everyone else reads."
)
_ADMIN = _NOTE + " Show last edition's lessons asks the new events.review agent about the earlier edition of the same event; it ships off with no agent set, and its answer is only stored for people to read."
_NOTES = {"ae": _NOTE, "sdr": _NOTE, "marketing": _NOTE, "admin": _ADMIN}
_SIMULATIONS = {"events-results-tab": ["marketing", "ae", "sdr", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Event Results tab', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
