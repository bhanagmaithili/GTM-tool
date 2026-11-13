"""The sequence editor's preview shows what the writer would really write for a prospect (13 Nov).

Revision ID: 463
Revises: 462
Create Date: 2026-11-13

Rakesh, 13 Nov: "Selecting a prospect should show what is actually written for that prospect." Approved as part A of the plan.

Schema: a new table outreach_draft_preview (one row per rep, step and person: what the writer wrote when asked from the preview). It is not a
draft: no enrollment, nothing to approve or send. Nothing existing changes.
Data: a What's new row only. Number 463 from CRM Agent (460 to 462 are others'); it revises 460, main's head when written: Build re-parents
it in landing order.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "463"
down_revision = "462"
branch_labels = None
depends_on = None

VERSION = "v5.10-preview"
_REP = (
    "In a sequence's Preview, pick a real prospect and press Write it for them on a step the writer writes. The preview then shows what would really be "
    "written for that person, in about a minute. Nobody is added to the campaign and nothing is sent. An orange note says when there is little to write from, "
    "such as no research on their company. It is an example: the real draft is written nearer its day. You can ask 30 times an hour."
)
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _REP}
_SIMULATIONS = {"rep-real-preview": ["ae", "sdr", "partner"], "admin-real-preview": ["admin"]}


def upgrade() -> None:
    op.create_table(
        "outreach_draft_preview",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("sequence_id", UUID(as_uuid=True), nullable=False),
        sa.Column("step_id", UUID(as_uuid=True), nullable=False),
        sa.Column("contact_id", UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(10), nullable=False, server_default="writing"),
        sa.Column("run_id", UUID(as_uuid=True), nullable=True),
        sa.Column("subject", sa.Text(), nullable=True),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("asked_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("user_id", "step_id", "contact_id", name="uq_outreach_draft_preview_one"),
    )
    op.create_index("ix_outreach_draft_preview_run", "outreach_draft_preview", ["run_id"])
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, :title, CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 13), "title": "Preview shows what is really written for a prospect", "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    op.drop_index("ix_outreach_draft_preview_run", table_name="outreach_draft_preview")
    op.drop_table("outreach_draft_preview")
