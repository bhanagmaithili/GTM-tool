"""What's new: the Event spend page, and the approval email switch for admins (Rakesh, 16 Nov).

Revision ID: 568
Revises: 567
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train (568 may be used by the
sibling follow-up 3b, so this is 569). Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "568"
down_revision = "567"
branch_labels = None
depends_on = None

VERSION = "v5.41-evspend"
_MARKETING = "There is a new Event spend page next to Approvals. It lists every event with what it is expected to cost, the logistics costs entered so far (travel, booth, goodies, shipping, other), the approval requests that are approved and the ones still waiting for an answer, with totals per currency. Amounts are never converted: a USD and a GBP event give two separate lines. Only approved requests count as approved spend; waiting ones are shown apart as pending approval. Nothing is paid or sent from this page."
_ADMIN = _MARKETING + " Admins also see an Event approvals card in Settings: the approval email switch (off, and nothing is emailed while it is off), who is copied, and the approval order for each kind of request."
_NOTES = {"marketing": _MARKETING, "admin": _ADMIN}
_SIMULATIONS = {"events-spend-view": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Event spend page', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
