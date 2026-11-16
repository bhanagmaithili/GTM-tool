"""Client permissions (Marketing, P-18): what each customer has agreed to let us use, with its sign-off and change log; and the advocacy rules row.

Revision ID: 616
Revises: 615
Create Date: 2026-11-16

New tables only, nothing touched, nothing to backfill. The number is a placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op

revision = "616"
down_revision = "615"
branch_labels = None
depends_on = None


def _user() -> sa.ForeignKey:
    return sa.ForeignKey("users.id", ondelete="SET NULL")


def upgrade() -> None:
    op.create_table(
        "client_permissions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("account_id", sa.Uuid(), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="requested"),
        sa.Column("granted_by_name", sa.String(length=200), nullable=True),
        sa.Column("granted_by_title", sa.String(length=200), nullable=True),
        sa.Column("scope", sa.Text(), nullable=True),
        sa.Column("granted_on", sa.Date(), nullable=True),
        sa.Column("expires_on", sa.Date(), nullable=True),
        sa.Column("evidence_url", sa.Text(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by_id", sa.Uuid(), _user(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_client_permissions_account", "client_permissions", ["account_id", "kind"])
    op.create_table(
        "client_permission_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("permission_id", sa.Uuid(), sa.ForeignKey("client_permissions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("by_id", sa.Uuid(), _user(), nullable=True),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_client_permission_events_permission", "client_permission_events", ["permission_id", "created_at"])
    op.create_table(
        "advocacy_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("case_study_needs_signoff", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("updated_by_id", sa.Uuid(), _user(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("advocacy_settings")
    op.drop_index("ix_client_permission_events_permission", table_name="client_permission_events")
    op.drop_table("client_permission_events")
    op.drop_index("ix_client_permissions_account", table_name="client_permissions")
    op.drop_table("client_permissions")
