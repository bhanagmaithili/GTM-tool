"""What's new: P5 (persona ads) campaigns stop at a cap of active or paused ones, which an admin can change.

Revision ID: 890
Revises: 834
Create Date: 2026-11-18

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train. Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "890"
down_revision = "834"
branch_labels = None
depends_on = None

VERSION = "v5.62-mktp5cap"
_NOTES = {
    "marketing": "P5 (persona ads) campaigns now stop at a limit: no more than 5 can be active or paused at once (planned and done ones do not count). Moving a sixth into active or paused is refused with a note; finish or plan one first. An admin changes the limit with the ad switches. Nothing is published or sent.",
    "admin": "A limit on P5 campaigns that are active or paused (5 until you change it): set it with the ad switches (p5_campaign_cap). Nothing is published or sent.",
}
_SIMULATIONS = {"marketing-p5-campaign-cap": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'P5 campaign limit', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 18), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
