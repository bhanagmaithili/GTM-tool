"""Feedback attachments: screenshots and screen recordings on a piece of feedback (Rakesh, 6 Nov).

Revision ID: 341
Revises: 338
Create Date: 2026-11-06

feedback_attachments holds each file's bytes and, for an image, a small preview. The bytes go 90 days after the task is live or
closed (gtm.modules.feedback.attachments.purge); the row stays, marked removed. Also the What's new row v4.49-attach, for the board's
people. Deploy re-points the revision at merge.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "341"
down_revision = "338"
branch_labels = None
depends_on = None

VERSION = "v4.49-attach"
_NOTE = (
    "Anyone giving feedback can now attach screenshots (png, jpg, webp) and a screen recording (mp4, webm, mov): drag them in, paste a "
    "screenshot, or pick files, up to 5. On the Feedback board each item shows a paperclip with thumbnails; click one to see it full size or play it."
)


def upgrade() -> None:
    op.create_table(
        "feedback_attachments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("feedback_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("feedback.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(5), nullable=False),
        sa.Column("content_type", sa.String(30), nullable=False),
        sa.Column("filename", sa.String(120), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("data", sa.LargeBinary(), nullable=True),
        sa.Column("thumbnail", sa.LargeBinary(), nullable=True),
        sa.Column("uploaded_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("removed_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_feedback_attachments_feedback", "feedback_attachments", ["feedback_id", "created_at"])
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Attach screenshots and recordings to feedback', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 6), "notes": json.dumps({who: _NOTE for who in ("ae", "sdr", "admin", "annie", "partner")}),
         "ids": json.dumps(["feedback-attachments"]), "personas": json.dumps({"feedback-attachments": ["ae", "sdr", "admin", "annie", "partner"]})},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    op.drop_index("ix_feedback_attachments_feedback", table_name="feedback_attachments")
    op.drop_table("feedback_attachments")
