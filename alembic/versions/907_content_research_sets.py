"""Content > Research (Marketing Phase 1, track D): one keyword set per planned slot, and the three columns a slot (a run created ahead) needs.

Revision ID: 907
Revises: 904
Create Date: 2026-11-21

Schema only, reversible, no backfill, no lock-heavy change:
  * content_sequence_runs gets three NULLable columns (slot_state, publish_on, brief JSONB). A nullable column with no default is a catalogue-only change in PostgreSQL 16, so no table rewrite. Every existing
    run keeps NULL: the old flow is unchanged and nothing reads these until a channel is switched onto the new flow.
  * content_research_sets: new table, one row per slot (unique run_id), cascade-deleted with its run.
  * What's new row v5.90-mktresrch (marketing, admin). Nothing is sent.
Number and parent are placeholders; Build renumbers on assembly.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "907"
down_revision = "904"
branch_labels = None
depends_on = None

VERSION = "v5.90-mktresrch"
_NOTES = {
    "marketing": "Content has a Research page for channels switched onto the new flow: each planned slot gets a suggested keyword set from the Search Console queries already stored (impressions and clicks; there is no search volume, difficulty or intent). The researcher edits and approves it, and the owner uses it in Plan. It is visible only to Raghav and the named researcher, and nothing is posted or sent.",
    "admin": "Content > Research (new flow only, off for every channel until you switch one on): suggest, edit, approve or reject a keyword set per slot. Name the researcher and planner by user id under the Content plan people setting. Reads stored Search Console rows only; no agent run, no paid call, nothing sent.",
}
_SIMULATIONS = {"marketing-content-research": ["marketing", "admin"]}


def upgrade() -> None:
    op.add_column("content_sequence_runs", sa.Column("slot_state", sa.String(12), nullable=True))
    op.add_column("content_sequence_runs", sa.Column("publish_on", sa.Date(), nullable=True))
    op.add_column("content_sequence_runs", sa.Column("brief", postgresql.JSONB(), nullable=True))
    op.create_table(
        "content_research_sets",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("run_id", sa.UUID(), sa.ForeignKey("content_sequence_runs.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("keywords", postgresql.JSONB(), server_default="[]", nullable=False),
        sa.Column("state", sa.String(12), server_default="suggested", nullable=False),
        sa.Column("min_impressions", sa.Integer(), nullable=True),
        sa.Column("suggested_at", sa.DateTime(), nullable=True),
        sa.Column("suggested_by_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("approved_by_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("approved_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Research for planned slots', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 21), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    op.drop_table("content_research_sets")
    op.drop_column("content_sequence_runs", "brief")
    op.drop_column("content_sequence_runs", "publish_on")
    op.drop_column("content_sequence_runs", "slot_state")
