"""What's new: upload an ads export on the Marketing dashboard (16 Nov).

Revision ID: 610
Revises: 609
Create Date: 2026-11-16

No schema change and no data change: a What's new row only. The number is a placeholder: Build re-parents it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "610"
down_revision = "609"
branch_labels = None
depends_on = None

VERSION = "v5.37-adsexport"
_MARKETING = "The Marketing dashboard has a new Ads exports card. Choose Upload export and pick the CSV you download from LinkedIn Campaign Manager or Reddit Ads. The platform is read from the file. You see the period, the platform and the spend, impressions, clicks and conversions, each currency on its own line (different currencies are never added together). A row that cannot be read is listed with its line number and the rest of the file is kept. The automatic review by the Marketing agent is off for now: until an admin switches it on you see 'Stored, review not started'."
_ADMIN = "Marketing can now upload LinkedIn Campaign Manager and Reddit Ads CSV exports on the Marketing dashboard (Ads exports card). They are stored with totals per currency. The Studio ads review (slot marketing.ads_review) starts only when you switch it on and the slot is ready in Studio; it is off by default because each run spends tokens. Sales roles cannot see or use the card. Nothing is sent to anyone."
_NOTES = {"marketing": _MARKETING, "admin": _ADMIN}
_SIMULATIONS = {"marketing-ads-export": ["marketing"], "admin-ads-export": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Ads export upload', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
