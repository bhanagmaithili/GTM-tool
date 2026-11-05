"""What's new: accounts with no AE or SDR join Older accounts to review, to be qualified first (Annie and admins; Rakesh, 5 Nov).

Revision ID: 320
Revises: 319
Create Date: 2026-11-05

No schema change: a What's new row only. Deploy re-chains it behind the open migrations. The queue entries come from
gtm/tools/send_to_older_review.py, on Rakesh's word.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "320"
down_revision = "319"
branch_labels = None
depends_on = None

VERSION = "v4.41-noowner"
_ANNIE = (
    "Older accounts to review also holds active accounts that have no AE or SDR, with the note \"No AE or SDR: assign after it qualifies\". They're "
    "re-qualified first, and you assign an AE and SDR once one qualifies (Approve puts it in the backlog with Assign AE / SDR); a Needs review "
    "comes to you to verify, and a Non-target is only recorded. The note goes once someone is on the account."
)
_NOTES = {"annie": _ANNIE, "admin": _ANNIE}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Accounts with no owner are qualified first', CAST(:notes AS jsonb), CAST('[]' AS jsonb), CAST('{}' AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 5), "notes": json.dumps(_NOTES)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
