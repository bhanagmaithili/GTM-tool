"""What's new: Review & send for Marketing content (R1).

Revision ID: 637
Revises: 636
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "637"
down_revision = "636"
branch_labels = None
depends_on = None

VERSION = "v5.41-mktreview"
_NOTES = {
    "marketing": "The Marketing menu has a new Review & send. Start a draft of a post, newsletter, page or ad copy with New piece, pick who approves it and send it for review. The approver sees it under To approve and approves it or sends it back with a note; you can both comment, and every step is kept in its history. Nothing is posted from here: you post an approved piece yourself.",
    "admin": "Marketing now has Review & send for content pieces: draft, send for review, approve or send back, with comments and history. It is only for people with Work in Marketing, separate from the email drafts in Sales and Partnerships, and it posts nothing. No permissions change.",
}
_SIMULATIONS = {"marketing-review-send": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Review & send', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
