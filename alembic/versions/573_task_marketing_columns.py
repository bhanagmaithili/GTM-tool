"""Marketing tasks: program, channel, approver, done-when, recurrence, depends-on, approval and import key.

Revision ID: 573
Revises: 572
Create Date: 2026-11-16

All nullable and additive: no row changes, nothing to backfill, no other module reads them. ``program`` moves out of ``action_payload`` into its own
column (the API still reads the old place for rows written before this). ``import_key`` makes the action-item import idempotent. The number is a
placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op

revision = "573"
down_revision = "572"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("tasks", sa.Column("program", sa.String(length=80), nullable=True))
    op.add_column("tasks", sa.Column("channel", sa.String(length=120), nullable=True))
    op.add_column("tasks", sa.Column("approver_id", sa.Uuid(), nullable=True))
    op.add_column("tasks", sa.Column("done_when", sa.Text(), nullable=True))
    op.add_column("tasks", sa.Column("recurrence", sa.String(length=16), nullable=True))
    op.add_column("tasks", sa.Column("depends_on_id", sa.Uuid(), nullable=True))
    op.add_column("tasks", sa.Column("approved_at", sa.DateTime(), nullable=True))
    op.add_column("tasks", sa.Column("approved_by_id", sa.Uuid(), nullable=True))
    op.add_column("tasks", sa.Column("import_key", sa.String(length=64), nullable=True))
    op.create_foreign_key("fk_tasks_approver_id_users", "tasks", "users", ["approver_id"], ["id"], ondelete="SET NULL")
    op.create_foreign_key("fk_tasks_approved_by_id_users", "tasks", "users", ["approved_by_id"], ["id"], ondelete="SET NULL")
    op.create_foreign_key("fk_tasks_depends_on_id_tasks", "tasks", "tasks", ["depends_on_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_tasks_program_channel", "tasks", ["program", "channel"], postgresql_where=sa.text("program IS NOT NULL"))
    op.create_index("ix_tasks_approver_id", "tasks", ["approver_id"], postgresql_where=sa.text("approver_id IS NOT NULL"))
    op.create_index("uq_tasks_import_key", "tasks", ["import_key"], unique=True, postgresql_where=sa.text("import_key IS NOT NULL"))


def downgrade() -> None:
    op.drop_index("uq_tasks_import_key", table_name="tasks")
    op.drop_index("ix_tasks_approver_id", table_name="tasks")
    op.drop_index("ix_tasks_program_channel", table_name="tasks")
    for name in ("fk_tasks_depends_on_id_tasks", "fk_tasks_approved_by_id_users", "fk_tasks_approver_id_users"):
        op.drop_constraint(name, "tasks", type_="foreignkey")
    for column in ("import_key", "approved_by_id", "approved_at", "depends_on_id", "recurrence", "done_when", "approver_id", "channel", "program"):
        op.drop_column("tasks", column)
