"""What's new: an approval request has its own page with documents and one history; emails to approvers stay off until switched on (Rakesh, 16 Nov).

Revision ID: 566
Revises: 565
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train. Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "566"
down_revision = "565"
branch_labels = None
depends_on = None

VERSION = "v5.40-evrequest"
_MARKETING = "Each approval request now has its own page, opened from the Approvals page or from the event card. It shows what the money is for, the amount, the vendor, who asked and when, the documents linked to it, and one history of every note, comment, change and answer with who and when. Add a note any time, link a document from the event, and the person who asked can correct the amount, vendor or purpose while it waits. Emails to approvers are off until an admin switches them on; nothing is sent today."
_ADMIN = _MARKETING + " Admins can press Send a test email to me on the Approvals page: one sample email goes to your own address only. An email carries only a link to the request page; approving is always done in the CRM."
_NOTES = {"marketing": _MARKETING, "admin": _ADMIN}
_SIMULATIONS = {"events-approval-request": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Approval request page', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
