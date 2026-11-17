"""A9-1: the website form web-roi-form is the lead source 'ROI calculator', with its What's new (17 Nov 2026).

Revision ID: 787
Revises: 786
Create Date: 2026-11-17

A website_forms row: lead type content_download, channel 'ROI calculator', Marketing (sales-side inbox, never partnership), active. It does nothing until an admin turns the
website webhook on (that switch stays OFF); deliveries need the signed Framer webhook, and nothing is sent outward. Idempotent: a row an admin already made is never changed, and the
What's new row is skipped if its version is there. Placeholder number: Build re-parents it onto its train.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "787"
down_revision = "786"
branch_labels = None
depends_on = None

VERSION = "v5.85-roiform"
_NOTES = {
    "admin": "Leads from the ROI calculator on the website now arrive with the source ROI calculator, and the calculator's inputs and result show on the lead card. Nothing happens until the website webhook is switched on in Settings, Lead automation.",
}
_SIMULATIONS = {"lead-roi-source": ["admin"]}


def upgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text(
            "INSERT INTO website_forms (id, workspace, form_key, label, lead_type, channel, side, active) "
            "VALUES (:id, 'sales', 'web-roi-form', 'ROI calculator', 'content_download', 'ROI calculator', 'sales', true) ON CONFLICT (form_key) DO NOTHING"
        ),
        {"id": uuid.uuid4()},
    )
    bind.execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'ROI calculator leads', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    bind.execute(sa.text("DELETE FROM website_forms WHERE form_key = 'web-roi-form'"))
