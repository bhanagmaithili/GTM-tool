"""What's new: a sequence's audience (inbound or outbound).

Revision ID: 678
Revises: 677
Create Date: 2026-11-16

A What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "678"
down_revision = "677"
branch_labels = None
depends_on = None

VERSION = "v5.44-seqaud"
_NOTES = {
    "marketing": "Each sequence now says who it is for: inbound (people who came to us) or outbound. Sequences with inbound in their name were set to inbound; admins can change it in the sequence's Settings. The marketing lead sequence picker lists only published inbound ones.",
    "admin": "Each sequence has a new Who it is for choice (inbound or outbound) in its Settings. Sequences with inbound in the name were set to inbound. In Settings, the marketing lead sequence picker lists only published inbound sequences.",
}
_SIMULATIONS = {"admin-sequence-audience": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Inbound sequences', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
