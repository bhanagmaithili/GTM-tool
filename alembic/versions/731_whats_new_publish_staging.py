"""What's new: a page or article goes to the website staging area; the website check marks it live. Also seeds the Studio Publisher slot, OFF.

Revision ID: 731
Revises: 730
Create Date: 2026-11-17

Seeds the slot marketing.content_publish (a workflow slot: an admin pastes the webhook in Settings, Agents & Workflows, once Studio has made the trigger) as OFF, and a What's new row.
Both are idempotent (ON CONFLICT DO NOTHING). The number is a placeholder until Build renumbers it onto its train ("renumber by Build").
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "731"
down_revision = "730"
branch_labels = None
depends_on = None

SLOT = "marketing.content_publish"
VERSION = "v5.52-mktpublish"
_NOTES = {
    "marketing": "An approved page or article can now go to the website staging area: fill in its address, meta texts and website section, then a team member deploys it in Framer. The CRM checks every hour (or press Refresh status on the piece or the list) and marks it posted by itself when the website shows it live, so there is no Mark as posted button for it. If the staged copy is edited or removed on the website, the piece says so. Press Send to website on the piece to put it on staging (its author, its approver or an admin). If an audit finds a serious problem with a staged page, the piece says Not ready to go live and why. Nothing goes live from the CRM, and nothing starts until an admin turns the website step on.",
}
_SIMULATIONS = {"marketing-publish-staging": ["marketing"]}


def upgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("INSERT INTO studio_job_slots (key, kind, studio_id, enabled, schedule) VALUES (:k, 'workflow', NULL, false, '') ON CONFLICT (key) DO NOTHING"), {"k": SLOT})
    bind.execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Publish to site', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    bind.execute(sa.text("DELETE FROM studio_job_slots WHERE key = :k AND webhook_sealed IS NULL"), {"k": SLOT})
