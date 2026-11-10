"""Sourcing sources: one row per source the research runs read, and where each has got to.

Revision ID: 389
Revises: 386
Create Date: 2026-11-10

``sourcing_sources`` is the catalog and the place each source has got to (source-state spec v1). Nothing is seeded. ``sourcing_settings.source_state_on`` is the switch that sends
the state to Studio and takes its source_results in: off. A What's new row for admins. Number from Deploy.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "389"
down_revision = "390"
branch_labels = None
depends_on = None

VERSION = "v4.84-sources"
_NOTE = "New for admins: Settings → Agents & Workflows → Sourcing sources lists every source the research reads (a catalog page, a conference, a feed) with where it has got to: the next page, when it was last read, how many new companies it gave, and whether it is resting. You can turn a source on or off, change its address (it then starts again from page 1) or reset it. Sending this to the research runs is a switch on the card, off until you turn it on."
_NOTES = {"admin": _NOTE}
_SIMULATIONS = {"admin-sourcing-sources": ["admin"]}


def upgrade() -> None:
    op.create_table(
        "sourcing_sources",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("source_id", sa.String(80), nullable=False, unique=True),
        sa.Column("channel", sa.String(24), nullable=False),
        sa.Column("motion", sa.String(4), nullable=False),
        sa.Column("name", sa.String(200), nullable=False, server_default=""),
        sa.Column("url_or_query", sa.String(500), nullable=False),
        sa.Column("geo", sa.String(80), nullable=True),
        sa.Column("params", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="100"),
        sa.Column("total_pages", sa.Integer(), nullable=True),
        sa.Column("next_page", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("last_mined_at", sa.DateTime(), nullable=True),
        sa.Column("last_new_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_seen_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("empty_streak", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("exhausted", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("exhausted_until", sa.Date(), nullable=True),
        sa.Column("last_status", sa.String(10), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("error_streak", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_run_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.CheckConstraint("channel IN ('g2_gartner','lookalike','tech_list','marketplace','hiring','conference','feed','tracxn','page_list','yc')", name="ck_sourcing_sources_channel"),
        sa.CheckConstraint("motion IN ('M1','M2','M3','M4')", name="ck_sourcing_sources_motion"),
    )
    op.create_index("ix_sourcing_sources_pick", "sourcing_sources", ["motion", "enabled", "exhausted", "last_mined_at"])
    op.add_column("sourcing_settings", sa.Column("source_state_on", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Sourcing sources', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 10), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    op.drop_column("sourcing_settings", "source_state_on")
    op.drop_table("sourcing_sources")
