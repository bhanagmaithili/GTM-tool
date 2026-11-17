"""What's new: the Reference pool page for Marketing (#41): the pool, requesting a reference, choosing a candidate, following it to the call.

Revision ID: 809
Revises: 808
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "809"
down_revision = "808"
branch_labels = None
depends_on = None

VERSION = "v5.85-refpool"
_NOTES = {
    "marketing": "The new Reference pool page (Customers > Reference pool) is where you ask for a reference for a prospect: add customers to the pool with their tags, request one, pick from the candidates, and follow it until the call is given. The customer's account owner approves first; nothing is sent from the page.",
    "admin": "Marketing now has a Reference pool page: the pool and its tags, requests for a prospect, candidates to choose from, and where each request stands. A customer is only offered while a granted, unexpired reference permission is on record, and the account owner approves before anything reaches them.",
}
_SIMULATIONS = {"marketing-reference-pool": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Reference pool page for Marketing', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
