"""Event leads: how a lead ended (Events E3): an end status, when and by whom, on the event lead's sidecar.

Revision ID: 625
Revises: 615
Create Date: 2026-11-16

Placeholder number and parent: Build re-parents it behind the migrations before it on its train. Every existing lead stays open (the new columns are empty). Nothing is
sent and nothing is deleted. Idempotent.
"""
import sqlalchemy as sa
from alembic import op

revision = "625"
down_revision = "624"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("ALTER TABLE event_lead_details ADD COLUMN IF NOT EXISTS end_status VARCHAR(60)"))
    bind.execute(sa.text("ALTER TABLE event_lead_details ADD COLUMN IF NOT EXISTS end_status_at TIMESTAMP WITH TIME ZONE"))
    bind.execute(sa.text("ALTER TABLE event_lead_details ADD COLUMN IF NOT EXISTS end_status_by_id UUID REFERENCES users(id) ON DELETE SET NULL"))
    bind.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_event_lead_details_end_status ON event_lead_details (event_id, end_status)"))


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DROP INDEX IF EXISTS ix_event_lead_details_end_status"))
    for column in ("end_status_by_id", "end_status_at", "end_status"):
        bind.execute(sa.text(f"ALTER TABLE event_lead_details DROP COLUMN IF EXISTS {column}"))
