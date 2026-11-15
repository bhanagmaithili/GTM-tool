"""Ownership health: the switch for the morning message to the Head of Sales, and its What's new (Rakesh, 15 Nov 2026).

Revision ID: 541
Revises: 540
Create Date: 2026-11-15

One boolean on deal_cycle_settings, off by default: the list works from day one, but no bell or task is sent until an admin turns it on after seeing the first list.
The number is a placeholder until Build renumbers it onto its train.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "541"
down_revision = "540"
branch_labels = None
depends_on = None

VERSION = "v5.24-own-health"
_ADMIN = "There is a new page, Ownership health (Team menu or /ownership-health). It lists every live account with no owner, no AE or no SDR, and every open deal whose owner or SDR differs from its account's, with who is on each, a suggested fix where one person clearly fits, and a link to fix it in the usual screen. Nothing is stored or changed for you: assign the owner and the row is gone on the next look. Partnerships accounts are judged on their partner owners. Customers with an AE and no SDR are shown for information and not counted. In Settings, Notifications, Deal cycle reminders, you can switch on the morning bell and My day task for the Head of Sales; it is off until you turn it on."
_NOTES = {"admin": _ADMIN}
_SIMULATIONS = {"admin-ownership-health": ["admin"]}


def upgrade() -> None:
    op.add_column("deal_cycle_settings", sa.Column("ownership_flag_on", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Ownership health list', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 15), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    op.drop_column("deal_cycle_settings", "ownership_flag_on")
