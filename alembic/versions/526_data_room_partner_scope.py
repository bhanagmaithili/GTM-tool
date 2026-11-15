"""Data room: who sees an item (Sales, Partnerships or both), its motion, where it came from, and the Partnerships Drive folder setting.

Revision ID: 526
Revises: 513
Create Date: 2026-11-14

Everything is additive and empty. Every existing item becomes Sales-only (scope 'sales'), so Sales sees what it saw before; the
Partnerships folder setting is blank, so nothing syncs until an admin pastes a folder. Number and parent are Build's to set in landing order.
"""
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

from alembic import op

revision = "526"
down_revision = "513"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("data_room_items", sa.Column("scope", sa.String(8), nullable=False, server_default="sales"))
    op.add_column("data_room_items", sa.Column("motion", sa.String(8), nullable=True))
    op.add_column("data_room_items", sa.Column("source", sa.String(16), nullable=True))
    op.add_column("data_room_items", sa.Column("drive_file_id", sa.Text(), nullable=True))
    op.add_column("data_room_items", sa.Column("removed_at", sa.DateTime(), nullable=True))
    op.create_check_constraint("ck_data_room_items_scope", "data_room_items", "scope IN ('sales','partner','shared')")
    op.create_index("ux_data_room_items_drive_file", "data_room_items", ["drive_file_id"], unique=True, postgresql_where=sa.text("drive_file_id IS NOT NULL"))
    op.create_index("ix_data_room_items_scope", "data_room_items", ["scope"])
    op.add_column("sales_library_settings", sa.Column("partner_folder_link", sa.Text(), nullable=True))
    op.add_column("sales_library_settings", sa.Column("partner_folder_reader_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True))
    op.add_column("sales_library_settings", sa.Column("partner_folder_sync_requested_at", sa.DateTime(), nullable=True))
    op.add_column("sales_library_settings", sa.Column("partner_folder_synced_at", sa.DateTime(), nullable=True))
    op.add_column("sales_library_settings", sa.Column("partner_folder_checked_at", sa.DateTime(), nullable=True))
    op.add_column("sales_library_settings", sa.Column("partner_folder_error", sa.Text(), nullable=True))
    op.add_column("sales_library_settings", sa.Column("partner_folder_summary", JSONB(), nullable=False, server_default="{}"))


def downgrade() -> None:
    for column in ("partner_folder_summary", "partner_folder_error", "partner_folder_checked_at", "partner_folder_synced_at", "partner_folder_sync_requested_at", "partner_folder_reader_id", "partner_folder_link"):
        op.drop_column("sales_library_settings", column)
    op.drop_index("ix_data_room_items_scope", table_name="data_room_items")
    op.drop_index("ux_data_room_items_drive_file", table_name="data_room_items")
    op.drop_constraint("ck_data_room_items_scope", "data_room_items", type_="check")
    for column in ("removed_at", "drive_file_id", "source", "motion", "scope"):
        op.drop_column("data_room_items", column)
