"""What's new: choose the From on an email written on a prospect (12 Nov).

Revision ID: 443
Revises: 442
Create Date: 2026-11-12

Rakesh, 12 Nov: one-off emails sent from a prospect get a From pick. No schema change: a What's new row only.
Number taken as the next after main's head (442); Build renumbers if it is taken.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "443"
down_revision = "442"
branch_labels = None
depends_on = None

VERSION = "v4.99-from-pick"
_REP = (
    "The email box on a prospect now lets you choose where it goes from. Your own email is still chosen to start with. You can pick one of your "
    "outreach inboxes or aliases instead; each shows how many it has left today, and the email counts on that inbox's day. "
    "Someone on a live deal, an email on a deal, and a reply in a conversation stay on the mailbox they belong to."
)
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _REP}
_SIMULATIONS = {"rep-email-from-pick": ["ae", "sdr", "partner"], "admin-email-from-pick": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, :title, CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "title": "Choose the From on a prospect email", "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
