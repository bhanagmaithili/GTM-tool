"""What's new: filter by tag, manage tags, tags in exports (14 Nov).

Revision ID: 494
Revises: 493
Create Date: 2026-11-14

No schema change: a What's new row only. 476 is a placeholder; Build renumbers in landing order.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "494"
down_revision = "493"
branch_labels = None
depends_on = None

VERSION = "v5.21-tag-cuts"
_NOTE = "Tags have more to them. A Tag filter on Accounts, Prospects and a campaign's People tab narrows the list to what carries the tag (on Accounts, accounts that carry it themselves). In the Tag menu, Manage my tags renames, shares or deletes a tag; anyone can put a shared tag on their records, and only its owner changes or deletes it. Exports of Accounts and Prospects get a Tags column with your tags and the shared ones, never anyone's private tag. The 30-day removal of a leaver's private tags is built but switched off; it stays off until it is turned on, and shared tags always stay."
_NOTES = {"ae": _NOTE, "sdr": _NOTE, "partner": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"rep-tag-cuts": ["ae", "sdr", "partner"], "admin-tag-cuts": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Filter by tag, manage tags, tags in exports', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
