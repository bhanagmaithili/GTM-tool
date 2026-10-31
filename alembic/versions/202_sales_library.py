"""Sales Library cache, proof points, ROI cell map, Beacon facts and prompt versions (spec 33.9, 33.14 to 33.16).

Revision ID: 202
Revises: 201
"""
from __future__ import annotations


import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

from alembic import op

revision = "202"
down_revision = "201"
branch_labels = None
depends_on = None

MASTER = "https://docs.google.com/spreadsheets/d/1JVLOOLbXgK36Wbmj1qtQ-fqly0skjOzbid3d2V9iVR8"


def upgrade() -> None:
    op.create_table(
        "sales_library_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("master_link", sa.Text(), nullable=False),
        sa.Column("reader_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("sync_requested_at", sa.DateTime(), nullable=True),
        sa.Column("sync_requested_by_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("last_sync_at", sa.DateTime(), nullable=True),
        sa.Column("last_sync_by_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("last_summary", JSONB(), nullable=False, server_default="{}"),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("modified_times", JSONB(), nullable=False, server_default="{}"),
        sa.Column("last_checked_at", sa.DateTime(), nullable=True),
        sa.Column("last_link_check_at", sa.DateTime(), nullable=True),
        sa.Column("templates_doc", sa.Text(), nullable=True),
        sa.Column("templates_export_pending", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("templates_exported_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.execute(f"INSERT INTO sales_library_settings (id, master_link) VALUES (1, '{MASTER}')")
    op.create_table(
        "sales_library_log",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("by_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("old_link", sa.Text(), nullable=True),
        sa.Column("new_link", sa.Text(), nullable=True),
        sa.Column("summary", JSONB(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "sales_library_item",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("motion", sa.String(8), nullable=False),
        sa.Column("tab", sa.Text(), nullable=False),
        sa.Column("row", sa.Integer(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("use", sa.Text(), nullable=True),
        sa.Column("package", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=True),
        sa.Column("link", sa.Text(), nullable=True),
        sa.Column("audience", sa.Text(), nullable=True),
        sa.Column("row_hash", sa.String(64), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("removed_at", sa.DateTime(), nullable=True),
        sa.Column("link_ok", sa.Boolean(), nullable=True),
        sa.Column("link_checked_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_sales_library_item_motion", "sales_library_item", ["motion"])
    op.create_table(
        "proof_point",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("industry", sa.Text(), nullable=False),
        sa.Column("client", sa.Text(), nullable=False),
        sa.Column("use_case", sa.Text(), nullable=True),
        sa.Column("metric", sa.Text(), nullable=True),
        sa.Column("impact", sa.Text(), nullable=True),
        sa.Column("video_name", sa.Text(), nullable=True),
        sa.Column("video_link", sa.Text(), nullable=True),
        sa.Column("row_hash", sa.String(64), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("removed_at", sa.DateTime(), nullable=True),
        sa.Column("link_ok", sa.Boolean(), nullable=True),
        sa.Column("link_checked_at", sa.DateTime(), nullable=True),
    )
    op.create_table(
        "roi_template_inputs",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("template_link", sa.Text(), nullable=False),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("tab", sa.Text(), nullable=False),
        sa.Column("cell", sa.String(12), nullable=False),
        sa.Column("unit", sa.Text(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_table(
        "beacon_facts_versions",
        sa.Column("version", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("facts", JSONB(), nullable=False, server_default="[]"),
        sa.Column("fx", JSONB(), nullable=False, server_default="{}"),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_by_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    # No claims to start with: Annie adds what's approved, and until then anything an agent wants to claim goes in the AE's checklist.
    op.execute("""INSERT INTO beacon_facts_versions (version, facts, fx, note) VALUES (1, '[]', '{"GBP_USD": 1.34}', 'How it started')""")
    op.create_table(
        "prompt_versions",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("key", sa.String(64), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("samples", JSONB(), nullable=False, server_default="[]"),
        sa.Column("example_output", sa.Text(), nullable=True),
        sa.Column("status", sa.String(8), nullable=False, server_default="active"),
        sa.Column("change_note", sa.Text(), nullable=True),
        sa.Column("created_by_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("key", "version", name="uq_prompt_versions_key_version"),
        sa.CheckConstraint("status IN ('active', 'draft', 'retired')", name="ck_prompt_versions_status"),
    )
    op.create_index("uq_prompt_versions_active", "prompt_versions", ["key"], unique=True, postgresql_where=sa.text("status = 'active'"))
    op.add_column("outreach_draft", sa.Column("prompt_key", sa.String(64), nullable=True))
    op.add_column("outreach_draft", sa.Column("prompt_version", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("outreach_draft", "prompt_version")
    op.drop_column("outreach_draft", "prompt_key")
    op.drop_index("uq_prompt_versions_active", table_name="prompt_versions")
    op.drop_table("prompt_versions")
    op.drop_table("beacon_facts_versions")
    op.drop_table("roi_template_inputs")
    op.drop_table("proof_point")
    op.drop_index("ix_sales_library_item_motion", table_name="sales_library_item")
    op.drop_table("sales_library_item")
    op.drop_table("sales_library_log")
    op.drop_table("sales_library_settings")
