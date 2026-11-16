"""What's new: accepting an expansion play hands the customer to its AE; the daily expansion check (D42).

Revision ID: 746
Revises: 745
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "746"
down_revision = "745"
branch_labels = None
depends_on = None

VERSION = "v5.57-mktexpand2"
_NOTES = {
    "marketing": "Accepting an expansion play card now hands the customer to its AE: an expansion deal is made for them and a draft email waits on their Review & send. Nothing is sent. A card needs the account to have an AE. An admin can also turn on a daily check that raises a card 90 days, 180 days and a year after a go-live, and 90 days before a renewal (off until they do).",
    "ae": "When Marketing accepts an expansion play for one of your customers, you get an expansion deal on the account and a draft email on Review & send. Edit it or leave it; it is never sent until you approve it.",
    "admin": "Expansion plays: accepting a card makes an expansion deal and a draft email for the account's AE (refused when the account has no AE). A new daily check, off until you turn it on under Expansion settings, raises cards for anniversaries and coming renewals. Go-live dates from the client roster load through a tool that shows what it would do first.",
}
_SIMULATIONS = {"marketing-expansion-handoff": ["marketing", "admin"], "rep-expansion-draft": ["ae"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Expansion plays hand off to the AE', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
