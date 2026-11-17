"""Review asks (D40): the Studio slot marketing.advocacy.review_ask (off) and the What's new row 'Review asks'.

Revision ID: 759
Revises: 758
Create Date: 2026-11-17

No new table: the ask log, permissions and content pieces already exist. The slot is seeded OFF with no Studio ID (an admin fills both in Settings). The monthly check and the sending switch
are Marketing settings, both off. Placeholder number: Build renumbers it onto its train.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "759"
down_revision = "758"
branch_labels = None
depends_on = None

SLOT = "marketing.advocacy.review_ask"
VERSION = "v5.57-reviewasks"
_NOTES = {"marketing": "Review asks: once a month the CRM drafts a Review ask for each customer who has a permission on record and is outside the 90-day cool-down. It lands in Review and send for the customer's account owner, then Raghav, with a review link that carries its source (G2, Capterra or Gartner). The owner sends it one-to-one from their own Gmail. Sending is off until Rakesh approves it, so for now nothing leaves the CRM. The new Review asks panel on Advocacy asks shows who may be asked and an audit of asks nobody closed."}
_SIMULATIONS = {"marketing-review-asks": ["marketing"]}


def upgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("INSERT INTO studio_job_slots (key, kind, studio_id, enabled, schedule) VALUES (:k, 'agent', NULL, false, '') ON CONFLICT (key) DO NOTHING"), {"k": SLOT})
    bind.execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Review asks', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    bind.execute(sa.text("DELETE FROM studio_job_slots WHERE key = :k"), {"k": SLOT})
