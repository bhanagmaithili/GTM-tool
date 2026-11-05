"""What's new: Sales Navigator account alerts (a company posted, or is preparing for growth) reach the account's owners (Rakesh, 5 Nov).

Revision ID: 306
Revises: 301
Create Date: 2026-11-06

No schema change: a What's new row only. The rule is watchtower/account_alerts.py.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "306"
down_revision = "301"
branch_labels = None
depends_on = None

VERSION = "v4.42-acctalerts"
_REP = "Sales Navigator alerts about one of your accounts, like it posted or is preparing for growth, now reach you in My day as \"<Account> has news on LinkedIn\"."
_ANNIE = "Sales Navigator account alerts (a company posted, or is preparing for growth) now match the account they name, so they no longer wait in Signals > Unmatched with the company in the person column."
_NOTES = {"ae": _REP, "sdr": _REP, "annie": _ANNIE, "admin": _ANNIE}
_SIMULATIONS = {"rep-account-news": ["ae", "sdr"], "annie-account-alerts": ["annie", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Account alerts reach their owners', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 6), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
