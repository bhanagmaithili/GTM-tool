"""Events P2b: participant people/title/persona/motion, the fit summary table, rank columns, and the two Studio slots (both OFF).

Revision ID: 562
Revises: 561
Create Date: 2026-11-15

Provisional number; depends on 561 (event_accounts). Nothing runs: the slots are disabled with no ID.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "562"
down_revision = "561"
branch_labels = None
depends_on = None
SLOTS = ("events.fit_score", "events.not_attending_rank")


def upgrade() -> None:
    for name, kind in (("person_name", sa.String()), ("title", sa.String()), ("persona", sa.String()), ("motion", sa.String(8)), ("people", postgresql.JSONB())):
        op.add_column("event_participations", sa.Column(name, kind, nullable=True))
    op.add_column("event_accounts", sa.Column("rank_score", sa.Integer))
    op.add_column("event_accounts", sa.Column("rank_reason", sa.Text))
    op.add_column("event_accounts", sa.Column("offer_ticket", sa.Boolean, nullable=False, server_default=sa.false()))
    op.create_table(
        "event_fit", sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True), sa.Column("event_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("events.id", ondelete="CASCADE"), nullable=False),
        sa.Column("workspace", sa.String(16), nullable=False, server_default="sales"), sa.Column("summary", postgresql.JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("accounts", postgresql.JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")), sa.Column("recommendation", sa.Text), sa.Column("scored_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("studio_run_log.id", ondelete="SET NULL")), sa.UniqueConstraint("event_id", "workspace", name="uq_event_fit_event"),
    )
    bind = op.get_bind()
    for key in SLOTS:
        bind.execute(sa.text("INSERT INTO studio_job_slots (key, kind, studio_id, enabled, schedule) VALUES (:key, 'agent', NULL, false, '') ON CONFLICT (key) DO NOTHING"), {"key": key})


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM studio_job_slots WHERE key IN ('events.fit_score', 'events.not_attending_rank')"))
    op.drop_table("event_fit")
    for name in ("offer_ticket", "rank_reason", "rank_score"):
        op.drop_column("event_accounts", name)
    for name in ("people", "motion", "persona", "title", "person_name"):
        op.drop_column("event_participations", name)
