"""What's new: the Account Backlog cards open and close, and the page scrolls (11 Nov).

Revision ID: 395
Revises: 390
Create Date: 2026-11-11

No schema change: a What's new row only. Number and parent from Deploy's file.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "395"
down_revision = "390"
branch_labels = None
depends_on = None

VERSION = "v4.77-cards"
_NOTE = "On the Account Backlog, Needs an owner on priority and Thin accounts are now cards you can open and close from their headings, with the count kept on the heading. A card with more than five rows starts closed, and the page remembers what you choose. The whole tab now scrolls, so the unassigned list below is always within reach."
_NOTES = {"admin": _NOTE}
_SIMULATIONS = {"admin-backlog-cards": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Backlog cards open and close', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 11), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
