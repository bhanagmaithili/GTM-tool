"""What's new: a campaign's email goes from an inbox of the person running it (12 Nov).

Revision ID: 440
Revises: 439
Create Date: 2026-11-12

Rakesh, 12 Nov: campaign nudges go to whoever sends, and the email goes from that person's own inbox. No schema change: a What's new row only.
Number taken as the next after 439 (aliases in Partnerships, which ships first); Build renumbers if it is taken.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "440"
down_revision = "439"
branch_labels = None
depends_on = None

VERSION = "v4.97-own-inbox"
_REP = (
    "A campaign's emails now always go from an outreach inbox of the person running the campaign, even when another rep's inbox emailed that person before. "
    "After a campaign changes hands, its next follow-up goes from the new sender's inbox as a new message with a Re: subject. "
    "Campaign tasks and nudges go to whoever runs the campaign."
)
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _REP}
_SIMULATIONS = {"rep-campaign-own-inbox": ["ae", "sdr", "partner"], "admin-campaign-own-inbox": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, :title, CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "title": "Your campaign sends from your own inbox", "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
