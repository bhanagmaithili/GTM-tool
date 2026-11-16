"""What's new: website forms reach the CRM by themselves (16 Nov 2026).

Revision ID: 602
Revises: 601
Create Date: 2026-11-16

No schema change: a What's new row only (admin; every switch it mentions is OFF). The number is a placeholder until Build renumbers it onto its train.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "602"
down_revision = "601"
branch_labels = None
depends_on = None

VERSION = "v5.40-webforms"
_ADMIN = "Website forms can now reach the CRM on their own. Settings, Integrations has a new Website forms card: paste the signing secret Framer shows for the webhook (it is never shown again), copy the webhook address, and say what each form is (demo request, contact sales, content download, event, partnership). Settings, Lead routing, Lead automation has two new switches, both off: Take website form submissions and Post new website leads to chat (the post says the lead is waiting for qualification). Every lead is still qualified before it is assigned. Nothing changes until you turn them on."
_NOTES = {"admin": _ADMIN}
_SIMULATIONS = {"admin-website-forms": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Website forms', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
