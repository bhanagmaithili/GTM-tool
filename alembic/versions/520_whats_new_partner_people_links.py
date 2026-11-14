"""What's new: partner account People card shows LinkedIn, email and phone; new-tab person links stay in Partnerships (14 Nov).

Revision ID: 520
Revises: 519
Create Date: 2026-11-14

No schema change: a What's new row only. The number is a placeholder until Deploy renumbers it onto its train.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "520"
down_revision = "519"
branch_labels = None
depends_on = None

VERSION = "v4.99-pplinks"
_PARTNER = "The People card on a partner account now shows each person's LinkedIn profile link and the same email and phone icons as a Sales account, and a person marked Do not contact says so. Names in Review & send, Replies, Paused campaigns and Waiting lists open the person in a new tab that stays in Partnerships (before, that tab opened the person inside Sales). Sales pages are unchanged."
_NOTES = {"partner": _PARTNER}
_SIMULATIONS = {"partner-people-links": ["partner"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Reaching the people at a partner account', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
