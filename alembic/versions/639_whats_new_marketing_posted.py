"""What's new: Approve and open, Mark as posted, more kinds of piece, approval settings (R2).

Revision ID: 639
Revises: 638
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "639"
down_revision = "638"
branch_labels = None
depends_on = None

VERSION = "v5.42-mktposted"
_NOTES = {
    "marketing": "Review & send goes further. An approver can now Approve and open, which approves a piece and opens its draft link. After you post an approved piece by hand, Mark as posted asks where, and keeps that address on the piece's asset. There are more kinds of piece: videos, share kits, website fixes, email templates and more. Nothing is posted or sent from here.",
    "admin": "Review & send has Approval settings (top right): a standing approver for each kind of piece, and a switch for single-use approval links, off until you turn it on. A link still needs the approver to sign in, and nothing is emailed by the CRM. Mark as posted keeps the posted address on the marketing asset.",
}
_SIMULATIONS = {"marketing-mark-posted": ["marketing"], "admin-approval-settings": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Mark as posted', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
