"""Press targets (Marketing, fix-list #21 B21-1): the analyst and press list, and its history.

Revision ID: 780
Revises: 779
Create Date: 2026-11-17

Two new tables; nothing touched, nothing to backfill. The same name at the same outlet is one live row (a unique index that ignores archived rows).
The numbers are placeholders until Build renumbers them onto its train.
"""
import sqlalchemy as sa
from alembic import op

revision = "780"
down_revision = "779"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "press_targets",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("outlet", sa.String(length=200), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False, server_default="other"),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="to_pitch"),
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("last_contact_on", sa.Date(), nullable=True),
        sa.Column("last_contact_set_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("last_contact_set_at", sa.DateTime(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("content_piece_id", sa.Uuid(), sa.ForeignKey("content_pieces.id", ondelete="SET NULL"), nullable=True),
        sa.Column("archived_at", sa.DateTime(), nullable=True),
        sa.Column("archived_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("uq_press_targets_name_outlet", "press_targets", [sa.text("lower(name)"), sa.text("lower(outlet)")], unique=True, postgresql_where=sa.text("archived_at IS NULL"))
    op.create_index("ix_press_targets_status", "press_targets", ["status", "updated_at"])
    op.create_index("ix_press_targets_owner", "press_targets", ["owner_id", "status"])
    op.create_table(
        "press_target_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("target_id", sa.Uuid(), sa.ForeignKey("press_targets.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_press_target_events_target", "press_target_events", ["target_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_press_target_events_target", table_name="press_target_events")
    op.drop_table("press_target_events")
    op.drop_index("ix_press_targets_owner", table_name="press_targets")
    op.drop_index("ix_press_targets_status", table_name="press_targets")
    op.drop_index("uq_press_targets_name_outlet", table_name="press_targets")
    op.drop_table("press_targets")
