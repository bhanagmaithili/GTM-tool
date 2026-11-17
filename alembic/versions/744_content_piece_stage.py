"""Content pieces: the approval stage a piece is in (a video has two: the script, then the final file).

Revision ID: 744
Revises: 743
Create Date: 2026-11-17

One column with a default of 1, so every existing piece is in stage 1, and the What's new row 'Video stages' (idempotent). The number is a placeholder ("renumber by Build").
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "744"
down_revision = "743"
branch_labels = None
depends_on = None


VERSION = "v5.53-mktvideo"
_NOTES = {"marketing": "A video is now one piece with two approval stages: the script is approved first, then the piece comes back to its author to attach the final file and is approved again. Give each step of a video a stage in Approval settings. Nothing is posted or sent."}
_SIMULATIONS = {"marketing-video-stages": ["marketing"]}


def upgrade() -> None:
    op.add_column("content_pieces", sa.Column("stage", sa.Integer(), server_default="1", nullable=False))
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Video stages', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    op.drop_column("content_pieces", "stage")
