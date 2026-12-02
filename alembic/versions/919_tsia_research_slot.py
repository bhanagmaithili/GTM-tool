"""TSIA research slot: the Studio agent "TSIA Scraper" for the blog Plan's TSIA research box.

Revision ID: 919
Revises: 918
Create Date: 2026-12-02

Data only, additive, reversible. The slot ``marketing.research.tsia`` is a Studio agent job with the agent's ID, seeded OFF: nothing is asked of the agent until an admin turns the slot on in
Settings -> Agents & Workflows. The agent reads public tsia.com pages only. Downgrade deletes the slot.
"""
import sqlalchemy as sa
from alembic import op

revision = "919"
down_revision = "918"
branch_labels = None
depends_on = None

SLOT = "marketing.research.tsia"
AGENT_ID = "6b0fc3138f053a402a30c440"


def upgrade() -> None:
    op.get_bind().execute(sa.text("INSERT INTO studio_job_slots (key, kind, studio_id, enabled, schedule) VALUES (:k, 'agent', :id, false, '') ON CONFLICT (key) DO NOTHING"), {"k": SLOT, "id": AGENT_ID})


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM studio_job_slots WHERE key = :k"), {"k": SLOT})
