"""Engage cards: the person's LinkedIn page, found by a web search, and What's new (10 Nov).

Revision ID: 392
Revises: 391
Create Date: 2026-11-10

Number and parent from Deploy's file (main's head is 389).
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "392"
down_revision = "391"
branch_labels = None
depends_on = None

VERSION = "v4.76-profile"
_REP = "On Engage on LinkedIn, a Sales Navigator card with no profile link now gets one. The CRM searches for the person's name and company, takes the first result only when it is their LinkedIn page and the name and company match, and shows Open profile with a small 'found by search' note. Check it is the right person before you message them. If nothing matches for sure, the card stays as it was. It only fills a blank: a profile link the alert, the CRM or you already have is never replaced."
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _REP}
_SIMULATIONS = {"rep-engage-profile-found": ["ae", "sdr", "partner", "admin"]}


def upgrade() -> None:
    op.add_column("engage_item", sa.Column("found_profile_url", sa.Text(), nullable=True))
    op.add_column("engage_item", sa.Column("found_profile_via", sa.String(8), nullable=True))
    op.add_column("engage_item", sa.Column("found_profile_at", sa.DateTime(), nullable=True))
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Profile links on Engage on LinkedIn', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 10), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    for column in ("found_profile_at", "found_profile_via", "found_profile_url"):
        op.drop_column("engage_item", column)
