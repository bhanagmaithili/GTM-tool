"""What's new: Settings has a screen for which sequence each lead type joins (16 Nov 2026).

Revision ID: 619
Revises: 618
Create Date: 2026-11-16

No schema change: a What's new row only (admin; every switch it mentions is OFF). The number is a placeholder until Build renumbers it onto its train.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "619"
down_revision = "618"
branch_labels = None
depends_on = None

VERSION = "v5.42-leadrules"
_ADMIN = "Settings, Lead routing now has a card, Marketing sequences by lead type: pick the Review and send sequence a marketing lead joins when it is given an SDR, for demo requests, contact sales, content downloads and events. Partnership leads stay held. Nothing starts until the sequence switch is on and the sequence is published; every step lands in the SDR's Review as a draft and nothing sends by itself."
_NOTES = {"admin": _ADMIN}
_SIMULATIONS = {"admin-lead-sequence-rules": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Sequences by lead type', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
