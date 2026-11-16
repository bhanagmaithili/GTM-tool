"""What's new: imported event accounts now wait for review and only the approver adds them (Events, 16 Nov).

Revision ID: 563
Revises: 562
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "563"
down_revision = "562"
branch_labels = None
depends_on = None

VERSION = "v5.38-evreview"
_MARKETING = "Accounts you import onto an event now wait for review instead of joining its list at once. The To review tab on the event's Accounts tab shows them, grouped, with the reasons for each. Only the person who approves event accounts adds them to the list, or ignores them with a reason; you can see each decision. Nothing is sent."
_REP = "Accounts imported onto an event now wait for review, and only the approver adds them to the event's list. Until then they do not show in the list, the booth schedule or a sequence start. Nothing is sent."
_ADMIN = "Imported event accounts now wait in a To review tab. Holders of the new Approve an event's accounts permission (give it to a person in Settings) and admins add each one to the event or ignore it with a reason; every decision is kept with who and when. Marketing can import and see the queue but cannot approve. Nothing is sent."
_NOTES = {"marketing": _MARKETING, "ae": _REP, "sdr": _REP, "admin": _ADMIN}
_SIMULATIONS = {"events-accounts-review": ["marketing", "ae", "sdr", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Event accounts review', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
