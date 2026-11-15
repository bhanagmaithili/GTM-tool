"""What's new: marketing leads have a side (Sales or Partnership) and a motion; partnership leads get their own inbox (15 Nov).

Revision ID: 545
Revises: 544
Create Date: 2026-11-15

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "545"
down_revision = "544"
branch_labels = None
depends_on = None

VERSION = "v5.32-lead-side"
_ADMIN = "Marketing leads now have a side, Sales or Partnership, and a motion (for example Partnership, M3 SI partners). Settings, Lead routing, Lead automation has two new switches, both off: Route partnership leads to Partnerships (to the partner SDR in Sourcing settings, no rotation) and 24-hour alert for partnership leads. Settings, Notifications, Chat spaces has a Partnership leads space; Edit it to choose who the alert tags. Partnership leads show in the new Partnerships, Marketing inbound, and never in the Sales inbox."
_MARKETING = "Every lead in Marketing inbound shows its side and motion. Leads the qualifier could not place wait in a new Unclear view; Which side? lets you choose Sales or Partnership and the motion, and Change side moves a waiting lead until it is accepted. A Sales lead that could also be a partner says so. Every move is in the lead's History. Partnership leads leave this inbox and go to Partnerships."
_SDR = "Leads in Marketing inbound now show their side and motion, and a Sales lead that could also be a partner says so. Partnership leads are no longer in this list; they go to the Partnerships team."
_PARTNER = "Marketing inbound is now in the Partnerships menu: leads that look like partners, with their motion (M3 SI partners, M5 Partners) and partner fit. Accept adds the partner company and a partner prospect with the partner SDR, never a Sales owner; Not a fit and Duplicate close a lead. A lead nobody has acted on in 24 hours shows Late: 24 hours, no one has acted."
_NOTES = {"admin": _ADMIN, "annie": _MARKETING, "sdr": _SDR, "ae": _SDR, "partner": _PARTNER}
_SIMULATIONS = {"admin-lead-side": ["admin"], "annie-lead-side": ["annie"], "rep-lead-side": ["sdr", "ae"], "partner-lead-side": ["partner"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Lead side and motion', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 15), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
