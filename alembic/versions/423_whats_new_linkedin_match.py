"""What's new: Is this them? suggestions, the acceptance wait, 30 days not accepted (12 Nov); and the 420 note says what really happens.

Revision ID: 423
Revises: 422
Create Date: 2026-11-12

What's new rows only: one inserted, and the text of 420's row (v4.88-lireads) corrected (it said an earlier invitation "says so and you decide": the step is now marked from it).
Number and parent from CRM Agent / Build.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "423"
down_revision = "422"
branch_labels = None
depends_on = None

VERSION = "v4.89-limatch"
OLD = "v4.88-lireads"
_REP = 'Watchtower\'s reads now suggest who a LinkedIn row is when it cannot be sure: Settings, Connections, LinkedIn catch-up shows "Is this them?" with Yes and No, one click, and a Yes settles the step. A LinkedIn message step waits for the acceptance of a pending invitation without holding the rest of the campaign, whether or not Watchtower sends for you; when they accept, the waiting messages come back one after another, and one still waiting 30 days after the invitation ends as "Not accepted after 30 days". Every read now also says how many of your LinkedIn steps are still waiting.'
_ADMIN = _REP
_OLD_NOTE = "A LinkedIn connect step is marked sent when Watchtower's reads show a pending invitation from you or a connection with that person, dated the day the invitation was sent and counted once. If they invited you, or only a conversation shows you are connected, the step is marked done and no connect is counted for you. Conversations that show only a member id are matched to the one person with an open message step of that exact name once you have sent something."
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _ADMIN}
_SIMULATIONS = {"rep-linkedin-is-this-them": ["ae", "sdr", "partner", "admin"]}


def upgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text("UPDATE release SET notes_by_persona = CAST(:notes AS jsonb) WHERE version = :version"),
        {"notes": json.dumps({role: _OLD_NOTE for role in ("ae", "sdr", "partner", "admin")}), "version": OLD},
    )
    bind.execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'LinkedIn: Is this them?, and the acceptance wait', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
