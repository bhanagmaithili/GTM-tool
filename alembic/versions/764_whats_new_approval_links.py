"""What's new: an approval link opens one piece for its approver, with or without Marketing access.

Revision ID: 764
Revises: 763
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there. Approval links are OFF until an admin turns them on, and nothing is sent.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "764"
down_revision = "763"
branch_labels = None
depends_on = None

VERSION = "v5.59-mktlink"
_NOTES = {
    "marketing": "An approval link now opens a small page with just that piece, who asked and which step, with Approve and Send back. It works for an account owner who is not in Marketing too, and only for the person the link names. Links stay off until an admin turns them on; nothing is sent.",
    "ae": "When a piece of content is about one of your accounts, you may be asked to check it through a link: it opens just that piece, with Approve and Send back. Nothing else of Marketing opens from it.",
    "sdr": "When a piece of content is about one of your accounts, you may be asked to check it through a link: it opens just that piece, with Approve and Send back. Nothing else of Marketing opens from it.",
    "admin": "Approval links open one piece for the person they name, in or out of Marketing, with Approve and Send back. They stay off until you turn them on under Approval settings; nothing is sent.",
}
_SIMULATIONS = {"content-approval-link": ["ae", "sdr", "marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Approval links', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
