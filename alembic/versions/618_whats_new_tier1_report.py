"""What's new: the weekly Tier 1 coverage report (G-20, 16 Nov 2026).

Revision ID: 618
Revises: 617
Create Date: 2026-11-16

No data change: a What's new row only. Placeholder number: Build re-parents it onto its train. Idempotent.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "618"
down_revision = "617"
branch_labels = None
depends_on = None

VERSION = "v5.39-tier1report"
_MARKETING = (
    "The Marketing menu has a new Tier 1 report. For each Tier 1 account it shows the week's touches, replies, meetings and intent signals, read from the same timelines as the account page, "
    "and which buying roles we were in touch with (a note shows when nobody spoke to the economic buyer or the champion). Use the arrows to move between weeks; Export downloads the week as a CSV. It only reads: nothing is changed or sent."
)
_NOTES = {"marketing": _MARKETING, "admin": _MARKETING + " Marketing roles and admins see it in the menu; Sales can read it but not change anything."}
_SIMULATIONS = {"marketing-tier1-report": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Tier 1 report', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
