"""What's new: event leads can be ended and converted to a deal (Events E3; 16 Nov).

Revision ID: 625
Revises: 624
Create Date: 2026-11-16

No schema change and no data change: a What's new row only. The number and parent are placeholders: Build re-parents it behind the migrations before it
on its train. Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "625"
down_revision = "624"
branch_labels = None
depends_on = None

VERSION = "v5.55-evleadflow"
_NOTE = (
    "Event leads on an event's Leads tab can now be finished off. Pick how a lead ended (converted to a deal, not interested, no response or closed) and it leaves the open list; "
    "an Ended filter still shows it, and the change is kept on the lead's history. Convert to deal makes a deal for the lead's company (or uses the company's open deal), links it and "
    "ends the lead as converted; pressing it twice gives the same deal, and if the company isn't in the CRM or has no owner it says so instead of guessing. "
    "If an admin switches it on in Settings → Alerts, whoever captured a hot lead gets one bell alert when it has had no demo, meeting or end status two days after the booth. Nothing is sent to anyone."
)
_ADMIN = (
    _NOTE + " The list of end statuses is kept in the events settings (the API field lead_end_statuses on /events/config; converted to deal is always first). "
    "The new alert, A hot event lead has had no follow-up, is in the bell only, off until switched on, and tells once per lead."
)
_NOTES = {"ae": _NOTE, "sdr": _NOTE, "marketing": _NOTE, "admin": _ADMIN}
_SIMULATIONS = {"events-lead-flow": ["marketing", "ae", "sdr", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Ending event leads and converting them to deals', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
