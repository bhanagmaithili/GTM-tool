"""Content pieces: who a founder or leader post is written for (the byline role of its approval chain).

Revision ID: 734
Revises: 733
Create Date: 2026-11-17

One nullable column, plus the What's new row 'Founder byline' (idempotent). The number is a placeholder ("renumber by Build").
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "734"
down_revision = "733"
branch_labels = None
depends_on = None

VERSION = "v5.54-mktbyline"
_NOTES = {"marketing": "When you start a Founder or leader post, pick Who is it for. That person is the byline step of its approval chain, after the writer's check. Nothing is posted or sent."}
_SIMULATIONS = {"marketing-founder-byline": ["marketing"]}


def upgrade() -> None:
    op.add_column("content_pieces", sa.Column("byline_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True))
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Founder byline', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    op.drop_column("content_pieces", "byline_id")
