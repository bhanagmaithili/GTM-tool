"""Marketing content sequences, S2: the agent step. Columns for what the Studio agent did, and the two Studio job slots (both off).

Revision ID: 675
Revises: 674
Create Date: 2026-11-16

Marketing only. A step may name an agent (``pipeline`` = the Marketing Content Pipeline workflow, ``sequence_run`` = the content sequence agent); a run keeps the state and the
plain-words message of that agent, the packaged result, and the extra pieces it made. The two slots are seeded OFF with their Studio ids; nothing starts until an admin turns the
switch on in Sequences and the slot on in Settings. The number is a placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "675"
down_revision = "674"
branch_labels = None
depends_on = None

SLOTS = {"marketing.content_pipeline": "6afa9be548f78db8f95bd38e", "marketing.content_sequence_run": "6afa710a99722414920c661a"}


def upgrade() -> None:
    op.add_column("content_sequence_steps", sa.Column("agent", sa.String(24)))
    op.add_column("content_sequence_runs", sa.Column("agent_state", sa.String(20)))
    op.add_column("content_sequence_runs", sa.Column("agent_message", sa.Text()))
    op.add_column("content_sequence_runs", sa.Column("agent_run_id", sa.Uuid()))
    op.add_column("content_sequence_runs", sa.Column("package", JSONB()))
    op.add_column("content_sequence_runs", sa.Column("agent_piece_ids", JSONB(), nullable=False, server_default="[]"))
    bind = op.get_bind()
    for key, studio_id in SLOTS.items():
        bind.execute(sa.text("INSERT INTO studio_job_slots (key, kind, studio_id, enabled, schedule) VALUES (:k, 'agent', :s, false, '') ON CONFLICT (key) DO NOTHING"), {"k": key, "s": studio_id})


def downgrade() -> None:
    bind = op.get_bind()
    for key in SLOTS:
        bind.execute(sa.text("DELETE FROM studio_job_slots WHERE key = :k"), {"k": key})
    for column in ("agent_piece_ids", "package", "agent_run_id", "agent_message", "agent_state"):
        op.drop_column("content_sequence_runs", column)
    op.drop_column("content_sequence_steps", "agent")
