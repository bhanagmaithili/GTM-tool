"""What's new: reference requests show up as tasks (the owner's answer, the requester's call) that close by themselves.

Revision ID: 849
Revises: 848
Create Date: 2026-11-18

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train. Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "849"
down_revision = "848"
branch_labels = None
depends_on = None

VERSION = "v5.62-mktreftask"
_NOTES = {
    "marketing": "A reference request now puts a task in My day. When you ask for a reference and pick a customer, their account owner gets 'Answer the reference request'. Once they approve, you get 'Hold the reference call'. It closes by itself when the call shows in a synced meeting and is marked given. Nothing is sent to a customer.",
    "sales": "When Marketing picks one of your customers as a reference, you get an 'Answer the reference request' task in My day. Say yes or no in Reference requests; nothing is sent to the customer until you approve.",
    "admin": "Reference requests create My day tasks: 'Answer the reference request' for the reference customer's account owner and 'Hold the reference call' for the requester after approval. They close on answer, cancel or call given. Nothing is sent.",
}
_SIMULATIONS = {"marketing-reference-tasks": ["marketing", "sales", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Reference tasks', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 18), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
