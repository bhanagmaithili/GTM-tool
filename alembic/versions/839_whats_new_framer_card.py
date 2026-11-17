"""What's new: a page goes to Framer as a draft, and the Framer states on the tool card.

Revision ID: 839
Revises: 838
Create Date: 2026-11-18

Only a What's new row (idempotent). The numbers are PLACEHOLDERS: Build renumbers this onto its train and re-parents it after the Framer train's slot migration (840).
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "839"
down_revision = "838"
branch_labels = None
depends_on = None

VERSION = "v5.91-framercard"
_NOTES = {
    "marketing": "An approved page (a pillar page) can now go to the website's Framer as a DRAFT: its tool card shows A draft in Framer with a link to open it (the staging preview when one is set, else the Framer project), tells you when it was edited in Framer, whether the FAQ section was filled, and who makes it live. The CRM never makes a page live: the website owner does that in Framer, and the CRM sees it go live by itself (every hour, or press Refresh status) and marks the piece Posted. The time shown is when the check first saw it live. There is no Mark as posted by hand for these pages while the Framer slot is on.",
    "admin": "Publish slots has a Website pages (Framer) slot: switch it on only after Rakesh's word and with the Framer key saved in Settings > Integrations. Set the live page base (the address a page will have, for example https://www.beacon.li/pillar/) and, if you have one, the staging base. Pages go to Framer as drafts only. While it is on, the Studio Send to website button for pages is off: there is one way for a page to go to the website.",
}
_SIMULATIONS = {"marketing-framer-page": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Pages go to Framer', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 18), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
