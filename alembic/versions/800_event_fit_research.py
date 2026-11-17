"""The event fit check (F2/F3): the events.fit_research Studio slot (OFF, no agent ID) and the event_fit_research table.

Revision ID: 800
Revises: 736
Create Date: 2026-11-17

The number is a placeholder until Build renumbers it onto its train. Nothing runs: the slot is disabled with no ID.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "800"
down_revision = "736"
branch_labels = None
depends_on = None
SLOT = "events.fit_research"


def upgrade() -> None:
    op.create_table(
        "event_fit_research",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "event_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("events.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("workspace", sa.String(16), nullable=False, server_default="sales"),
        sa.Column("verdict", sa.String(20)),  # the FINAL verdict, computed by the CRM from the thresholds
        sa.Column("research_verdict", sa.String(20)),  # what the research agent said before the CRM joined its own data
        sa.Column("why", sa.Text),
        sa.Column("gates", postgresql.JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("evidence_mix", postgresql.JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("confidence", sa.String(10)),
        sa.Column("complete", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("audience_profile", sa.Text),
        sa.Column("own_commitment", sa.Text),
        sa.Column("companies", postgresql.JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("sources", postgresql.JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("conflicts", postgresql.JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("competitors_present", postgresql.JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("themes", postgresql.JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("gaps", postgresql.JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("issues", postgresql.JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("thresholds", postgresql.JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("source", sa.String(10), nullable=False, server_default="run"),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("studio_run_log.id", ondelete="SET NULL")),
        sa.Column("scored_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("event_id", "workspace", name="uq_event_fit_research_event"),
    )
    op.get_bind().execute(
        sa.text(
            "INSERT INTO studio_job_slots (key, kind, studio_id, enabled, schedule) VALUES (:key, 'agent', NULL, false, '') ON CONFLICT (key) DO NOTHING"
        ),
        {"key": SLOT},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM studio_job_slots WHERE key = :key"), {"key": SLOT})
    op.drop_table("event_fit_research")
