"""What's new: connecting a mailbox now also asks for permission to make drafts, for press and analyst pitches (B21).

Revision ID: 898
Revises: 897
Create Date: 2026-11-18

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there. Nothing is sent; a pitch is only ever a draft in its author's own mailbox.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "898"
down_revision = "897"
branch_labels = None
depends_on = None

VERSION = "v5.99-gmaildraft"
_NOTES = {
    "marketing": "A press or analyst pitch can now be made as a draft in your own Gmail when it is approved, and you send it from Gmail yourself. For that, connect your mailbox again once: Google will ask for permission to make drafts. The CRM never sends it.",
    "admin": "Connecting a mailbox now also asks Google for permission to make drafts (gmail.compose). It is used only for press and analyst pitches, which become drafts in the author's own mailbox. If your Google app limits permissions, add this one. Mailboxes connected before need connecting again to make drafts.",
}
_SIMULATIONS = {"marketing-gmail-draft": ["marketing"], "admin-gmail-draft": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Pitches as Gmail drafts', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 18), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
