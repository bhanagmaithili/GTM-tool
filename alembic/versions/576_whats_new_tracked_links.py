"""What's new: tracked links for marketing assets (M2 phase 2, item 11; 16 Nov).

Revision ID: 576
Revises: 575
Create Date: 2026-11-16

No schema change and no data change: a What's new row only. The number and parent are placeholders: Build re-parents it behind the marketing_assets
migration (575) on its train. Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "576"
down_revision = "575"
branch_labels = None
depends_on = None

VERSION = "v5.38-tracklink"
_MARKETING = (
    "The Marketing dashboard has a new Assets and tracked links card. Add a post, newsletter, community card or share kit with its title, kind and address, then press "
    "Copy tracked link on its row. The link is the same address with utm_source, utm_medium, utm_campaign and utm_content filled in for you; pressing it again gives the "
    "same link. Leads that come through it keep those fields in the lead inbox and show the asset they matched. Community is also a new marketing channel. "
    "Nothing is sent to anyone, and nothing existing changes."
)
_ADMIN = (
    "Marketing can now keep a record per post, newsletter, community card or share kit (Marketing dashboard, Assets and tracked links card) and copy a tracked link for it. "
    "A lead that arrives with that link's campaign or asset gets the asset recorded next to its UTM fields, and it never stops a lead if there is no match. "
    "The kinds of asset are a list you edit in Settings under Fields and options (Marketing asset kinds). Community is added to the built-in marketing channels; "
    "channel lists you already saved are not changed. Only marketing roles and admins see the card."
)
_NOTES = {"marketing": _MARKETING, "admin": _ADMIN}
_SIMULATIONS = {"marketing-tracked-links": ["marketing"], "admin-tracked-links": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Tracked links', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
