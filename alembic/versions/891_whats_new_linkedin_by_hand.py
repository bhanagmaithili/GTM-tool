"""What's new: an approved LinkedIn post has a Copy post and open LinkedIn button (posted by a person, nothing automated).

Revision ID: 891
Revises: 890
Create Date: 2026-11-18

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there. The CRM posts nothing and never calls LinkedIn.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "891"
down_revision = "890"
branch_labels = None
depends_on = None

VERSION = "v5.99-lihand"
_NOTES = {
    "marketing": "An approved LinkedIn post now has a button, Copy post and open LinkedIn. It copies the text and opens the profile of the person the post is for (else the company page). Paste it there, add the images yourself, then press Mark as posted. The CRM posts nothing.",
    "admin": "Publish slots has a LinkedIn addresses card: save the company page and each founder's own profile address once. The button on an approved LinkedIn post opens the right one. The CRM never calls LinkedIn.",
}
_SIMULATIONS = {"marketing-linkedin-by-hand": ["marketing"], "admin-linkedin-addresses": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Post on LinkedIn by hand', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 18), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
