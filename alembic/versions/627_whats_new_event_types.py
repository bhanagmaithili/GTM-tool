"""What's new: roundtables and webinars have their own checklist (E4, G-21; 16 Nov).

Revision ID: 627
Revises: 626
Create Date: 2026-11-16

No schema change and no data change: a What's new row only. The number and parent are placeholders: Build re-parents it behind 626 on its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "627"
down_revision = "626"
branch_labels = None
depends_on = None

VERSION = "v5.60-evtypes"
_NOTE = (
    "A roundtable or a webinar now gets its own checklist instead of the tradeshow one. A roundtable lists the venue or room, speakers, guest invites, agenda, catering, the day-of run sheet and the follow-up. "
    "A webinar lists the platform, registration page, speakers and hosts, promotion email drafts, reminders, a dry run, the recording and the follow-up. Neither asks for booth, shipping, travel or goodies, and the "
    "Logistics tab says so instead of showing empty booth and travel sections. An event can also carry a format label (Roundtable, Fireside chat, Dinner or your own words): it shows on the event and in the list and "
    "does not change the type or the checklist. The Quoted stage reads Costed on these two types, and Confirmed asks for a finance approval but not an organiser's agreement. Admins can edit the template rows. "
    "Nothing is sent, no existing event is changed, and tradeshows work as before."
)
_NOTES = {"ae": _NOTE, "sdr": _NOTE, "marketing": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"events-type-checklists": ["ae", "sdr", "marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Roundtable and webinar checklists', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
