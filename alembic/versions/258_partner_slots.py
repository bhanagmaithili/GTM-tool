"""Partnerships' own Agent Studio jobs (spec 46.12), and M5 targets in Partner sourcing (46.6).

Revision ID: 258
Revises: 255
Create Date: 2026-11-04

- The partner.* slots that weren't there yet, with their Studio IDs, all OFF: nothing runs or spends credits until an
  admin pastes a workflow's webhook and turns it on in Settings > Agents & Workflows (Rakesh, 4 Nov). partner.research
  is already there with its webhook, and stays as it is.
- ``sourcing_accounts.motion`` may hold M5: partner research sends some targets back as M5.

Revises 255 for now; whoever merges re-points ``down_revision`` at main's single head, so the chain keeps one head.
"""
import sqlalchemy as sa
from alembic import op

revision = "258"
down_revision = "255"
branch_labels = None
depends_on = None

# key, kind, Studio ID (46.12)
SLOTS = (
    ("partner.rework", "agent", "6ae95d1332d1d73c0ddddbbf"),
    ("partner.prospecting", "workflow", "6ae95d936c5ef4080035e14f"),
    ("partner.intent", "workflow", "6ae95dcf3b3f545cf6879a33"),
    ("partner.outreach_drafter", "agent", "6ae95de9d096b5b21f3da601"),
    ("partner.reply_agent", "agent", "6ae95de9d096b5b21f3da62a"),
    ("partner.deal_cycle", "workflow", "6ae95e1b1ff8201f0786a17d"),
    ("partner.deal_cycle.single", "agent", "6ae95e08d9d5c3ee54773c75"),
)


def upgrade() -> None:
    bind = op.get_bind()
    for key, kind, studio_id in SLOTS:
        bind.execute(
            sa.text("INSERT INTO studio_job_slots (key, kind, studio_id, enabled, schedule) VALUES (:key, :kind, :id, false, '') ON CONFLICT (key) DO NOTHING"),
            {"key": key, "kind": kind, "id": studio_id},
        )
    op.drop_constraint("ck_sourcing_accounts_motion", "sourcing_accounts", type_="check")
    op.create_check_constraint("ck_sourcing_accounts_motion", "sourcing_accounts", "motion IN ('M1', 'M2', 'M3', 'M4', 'M5')")


def downgrade() -> None:
    # An M5 row is a partner row: it reads as M3 again, the motion that ran it.
    op.execute("UPDATE sourcing_accounts SET motion = 'M3' WHERE motion = 'M5'")
    op.drop_constraint("ck_sourcing_accounts_motion", "sourcing_accounts", type_="check")
    op.create_check_constraint("ck_sourcing_accounts_motion", "sourcing_accounts", "motion IN ('M1', 'M2', 'M3', 'M4')")
    op.get_bind().execute(
        sa.text("DELETE FROM studio_job_slots WHERE key = ANY(:keys) AND webhook_sealed IS NULL AND NOT enabled"), {"keys": [key for key, _, _ in SLOTS]}
    )
