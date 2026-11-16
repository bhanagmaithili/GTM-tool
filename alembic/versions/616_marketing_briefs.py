"""Marketing briefs: what Marketing means to make, by when, for whom (M2, item 7; 16 Nov).

Revision ID: 616
Revises: 615
Create Date: 2026-11-16

Provisional number and parent: Build renumbers it onto the train. New table only, no existing row is touched.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "616"
down_revision = "615"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "marketing_briefs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("asset_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("marketing_assets.id", ondelete="SET NULL")),
        sa.Column("program", sa.String(200)),
        sa.Column("channel", sa.String(120)),
        sa.Column("goal", sa.Text),
        sa.Column("audience", sa.Text),
        sa.Column("due_on", sa.Date),
        sa.Column("owner_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("status", sa.String(40), nullable=False, server_default="planned"),
        sa.Column("source", sa.String(40), nullable=False, server_default="manual"),
        sa.Column("source_ref", sa.String(300)),
        sa.Column("task_id", postgresql.UUID(as_uuid=True)),
        sa.Column("created_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_marketing_briefs_due_on", "marketing_briefs", ["due_on"])
    op.create_index("ix_marketing_briefs_asset_id", "marketing_briefs", ["asset_id"])


def downgrade() -> None:
    op.drop_index("ix_marketing_briefs_asset_id", table_name="marketing_briefs")
    op.drop_index("ix_marketing_briefs_due_on", table_name="marketing_briefs")
    op.drop_table("marketing_briefs")
