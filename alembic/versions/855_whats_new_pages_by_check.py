"""What's new: a page is posted by the website check, never by hand; the staging preview link is on the page.

Revision ID: 855
Revises: 854
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train. Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "855"
down_revision = "854"
branch_labels = None
depends_on = None

VERSION = "v5.62-pagecheck"
_NOTES = {
    "marketing": "A page is never marked as posted by hand any more. It goes to the website staging area, a team member takes it live, and the CRM marks it posted when it sees it live. When the website step wrote a staging preview address, a Framer staging preview link shows on the page.",
    "admin": "Pages have no Mark as posted by hand, whatever their website section: the website check marks them posted when it sees them live (the server refuses a hand-post too). The piece shows a Framer staging preview link when one was written. Other kinds are unchanged.",
}
_SIMULATIONS = {"marketing-pages-by-check": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Pages by check', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
