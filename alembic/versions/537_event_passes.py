"""Events P2c: event passes (a Sales to Marketing hand-off), their history, stored suggestions, and the events.pass_suggestions slot (OFF).

Revision ID: 537
Revises: 536
Create Date: 2026-11-15

Provisional number; depends on 536. Nothing runs and nothing is sent. The approver chain and the passes included are event settings, not rows here.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "537"
down_revision = "536"
branch_labels = None
depends_on = None


def _uuid(name: str, *args, **kwargs) -> sa.Column:
    return sa.Column(name, postgresql.UUID(as_uuid=True), *args, **kwargs)


def upgrade() -> None:
    op.create_table(
        "event_passes", _uuid("id", primary_key=True), _uuid("event_id", sa.ForeignKey("events.id", ondelete="CASCADE"), nullable=False), sa.Column("workspace", sa.String(16), nullable=False, server_default="sales"),
        _uuid("company_id", sa.ForeignKey("companies.id", ondelete="SET NULL")), _uuid("prospect_id", sa.ForeignKey("contacts.id", ondelete="SET NULL")), sa.Column("person", sa.String, nullable=False),
        _uuid("nominated_by", sa.ForeignKey("users.id", ondelete="SET NULL")), sa.Column("state", sa.String(32), nullable=False, server_default="nominated"), sa.Column("sponsored", sa.Boolean, nullable=False, server_default=sa.false()),
        _uuid("task_id"), sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()), sa.Column("updated_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_event_passes_event", "event_passes", ["event_id"])
    op.create_table(
        "event_pass_history", _uuid("id", primary_key=True), _uuid("pass_id", sa.ForeignKey("event_passes.id", ondelete="CASCADE"), nullable=False), sa.Column("workspace", sa.String(16), nullable=False, server_default="sales"),
        sa.Column("state", sa.String(32), nullable=False), _uuid("actor_id", sa.ForeignKey("users.id", ondelete="SET NULL")), sa.Column("at", sa.DateTime, nullable=False, server_default=sa.func.now()), sa.Column("note", sa.Text),
    )
    op.create_index("ix_event_pass_history_pass", "event_pass_history", ["pass_id", "at"])
    op.create_table(
        "event_pass_suggestions", _uuid("id", primary_key=True), _uuid("event_id", sa.ForeignKey("events.id", ondelete="CASCADE"), nullable=False), sa.Column("workspace", sa.String(16), nullable=False, server_default="sales"),
        sa.Column("suggestions", postgresql.JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")), _uuid("run_id", sa.ForeignKey("studio_run_log.id", ondelete="SET NULL")),
        sa.Column("scored_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
    )
    op.get_bind().execute(sa.text("INSERT INTO studio_job_slots (key, kind, studio_id, enabled, schedule) VALUES ('events.pass_suggestions', 'agent', NULL, false, '') ON CONFLICT (key) DO NOTHING"))


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM studio_job_slots WHERE key = 'events.pass_suggestions'"))
    op.drop_table("event_pass_suggestions")
    op.drop_table("event_pass_history")
    op.drop_table("event_passes")
