"""What's new: the Approvals page lists event approval requests in one place; a Finance role sees only that (Rakesh, 16 Nov).

Revision ID: 565
Revises: 564
Create Date: 2026-11-16

No schema change: a What's new row only (users.role is a plain string, so the Finance role needs no migration). The number is a
placeholder until Build renumbers it onto its train. Idempotent: the row is skipped if the version is already there. Finance has no
persona in What's new (it sees nothing but the Approvals page), so the note is for Marketing and admins.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "565"
down_revision = "564"
branch_labels = None
depends_on = None

VERSION = "v5.37-evfinance"
_MARKETING = "There is a new Approvals page in the menu. It lists every event's approval requests in one place: the event, its dates and organiser, the amount, what it is for, who asked and when, each person's answer and who is still needed, with the event's files beside it. You can leave a comment on a request. A new Finance role can sign in and see only this page; admins give it in Settings, Team. Nothing is sent."
_ADMIN = _MARKETING + " Finance can answer a request only where the approval order names them, the same rule as on the event page."
_NOTES = {"marketing": _MARKETING, "admin": _ADMIN}
_SIMULATIONS = {"events-approvals-page": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Approvals page and Finance role', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
