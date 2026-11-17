"""What's new: the Staged - ready to go live card, and the Ready to go live in Framer row for the website owner.

Revision ID: 818
Revises: 817
Create Date: 2026-11-17

Only a What's new row (idempotent). The number is a PLACEHOLDER: Build renumbers it onto its train and re-parents it after the train head.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "818"
down_revision = "817"
branch_labels = None
depends_on = None

VERSION = "v5.82-mktstaged"
_NOTES = {
    "marketing": "A page on the website staging area now has a Staged - ready to go live card on Review & send: the link to the staged page, a Staged or Live chip and a Refresh status button. The website owner sees each staged page on My day as one row, Ready to go live in Framer, with no separate task; it leaves the list by itself when the website shows the page live. An admin names the website owner under Approval settings, Who holds each role. Nothing goes live from the CRM.",
}
_SIMULATIONS = {"marketing-staged-card": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Staged page card', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
