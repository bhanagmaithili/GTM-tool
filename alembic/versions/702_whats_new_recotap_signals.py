"""What's new: Recotap engaged and visiting accounts from a CSV become signals on the account (Ask 18, 16 Nov).

Revision ID: 702
Revises: 701
Create Date: 2026-11-16

No schema change: a What's new row only. Provisional number and parent; Build renumbers it.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "702"
down_revision = "701"
branch_labels = None
depends_on = None

VERSION = "v5.66-recotap"
_NOTES = {
    "admin": "Marketing, Newsletter replies now also has Recotap accounts: upload a Recotap export of engaged or visiting accounts (a domain column; optional name, activity type, date, campaign, page, score, journey stage). Check the file first. Each row becomes one signal, once, and shows on that account's timeline for everyone who can see the account; domains the CRM does not know wait in triage. Signals posted one at a time by a marketing tool show there too. It all follows the marketing-signals switch in Intent settings, which ships OFF: nothing is kept or shown until an admin turns it on. No alert is raised and nothing is sent.",
    "marketing": "Newsletter replies has a Recotap accounts card: upload the Recotap export of engaged or visiting accounts, check it, and each row shows on that account's timeline for everyone who can see the account (so does a signal a marketing tool posts one at a time). It stays off until an admin turns on marketing signals; nothing is sent."
}
_SIMULATIONS = {"admin-recotap-signals": ["admin"], "marketing-recotap-signals": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Recotap accounts as signals', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
