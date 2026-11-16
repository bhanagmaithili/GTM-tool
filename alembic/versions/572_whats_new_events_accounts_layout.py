"""What's new: the event Accounts tab is one column with a jump bar and collapsible sections and Booth and Passes fit a phone (Rakesh, 16 Nov).

Revision ID: 572
Revises: 570, 563
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
It names both open heads (570 logistics layout and 563 events review) as parents, so this branch has a single head; Build re-parents it in landing order.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "572"
down_revision = ("570", "563")
branch_labels = None
depends_on = None

VERSION = "v5.44-evaccounts"
_MARKETING = "The Accounts tab on an event now has sections under a jump bar: Event list, To review, Booth schedule and Passes (and Ignored when something is ignored). Each has a title and a count and can be folded away; the page remembers which you folded. Booth schedule and Passes now fit on a phone, and on a phone each company is a card with its group, CRM status, AE and SDR. Owners show with their whole name, and one who has left the team is marked. Nothing is sent and nothing is removed."
_REP = "The Accounts tab on an event now has sections under a jump bar: Event list, To review, Booth schedule and Passes. Each has a title and a count and can be folded away. On a phone each company is a card, and the AE and SDR show with their whole names. Nothing is sent and nothing is removed."
_NOTES = {"marketing": _MARKETING, "ae": _REP, "sdr": _REP, "admin": _MARKETING}
_SIMULATIONS = {"events-accounts-layout": ["marketing", "ae", "sdr", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Event accounts layout', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
