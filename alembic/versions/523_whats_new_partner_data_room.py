"""What's new: the Data room for Partnerships, with its own Drive folder (Rakesh, 14 Nov).

Revision ID: 523
Revises: 522
Create Date: 2026-11-15

No schema change: a What's new row only. Number and parent are Build's to set in landing order.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "523"
down_revision = "522"
branch_labels = None
depends_on = None

VERSION = "v5.22-p-dataroom"
_PARTNER = (
    "Partnerships now has a Data room: open Data room in the Partnerships menu. It is the same page Sales uses, but it shows the collateral for partners and the items shared with Sales, "
    "and none of Sales' own. Items from the Partnerships Drive folder carry a Partnerships badge, and shared ones say Both. Open, preview or copy a link as usual. "
    "The Partnerships folder is empty until an admin sets it up in Settings, Sales Library."
)
_ADMIN = (
    _PARTNER + " To connect the folder, paste its Google Drive link under Settings, Sales Library, Partnerships Data room folder, then press Sync now. It is read every hour. "
    "On an item's Edit form, Who sees it chooses Sales, Partnerships or Both, and Motion (M1 to M5) sets the side: M3 and M5 are for Partnerships. Nothing that exists today moves; every current item stays with Sales until you change it."
)
_SALES = "Nothing changes in your Data room. Every item is still yours; an item an admin marks Both now shows a Both badge. Partnerships' own folder never shows here."
_NOTES = {"partner": _PARTNER, "admin": _ADMIN, "ae": _SALES, "sdr": _SALES}
_SIMULATIONS = {"partner-data-room": ["partner", "admin"], "admin-partner-data-room-folder": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'A Data room for Partnerships', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 15), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
