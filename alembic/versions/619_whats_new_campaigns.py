"""What's new: the Marketing campaigns (M2, item 7; 16 Nov).

Revision ID: 619
Revises: 618
Create Date: 2026-11-16

No schema change and no data change: a What's new row only. The number and parent are placeholders: Build re-parents it behind the migrations before it
on its train. Idempotent: the row is skipped if the version is already there.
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

VERSION = "v5.40-campaigns"
_MARKETING = (
    "Marketing's Calendar page now has Campaigns. A campaign holds its goal, a budget cap, its dates and the landing address its tracked link points at; Copy tracked link gives that address with the campaign's utm source, medium and campaign, "
    "so leads that come through it carry the campaign. Briefs and assets can be put in a campaign, and the campaign shows how many of each it holds. The budget cap is a number to compare spend against: nothing is spent or sent."
)
_ADMIN = (
    "New table marketing_campaigns and /marketing/campaigns (marketing roles and admins only); nullable campaign_id on marketing_briefs and marketing_assets. An asset put in a campaign takes the campaign's key as its campaign, "
    "so its tracked link and lead matching carry it. The tracked link is the landing address plus utm_source, utm_medium, utm_campaign. The budget cap is informational and nothing enforces it."
)
_NOTES = {"marketing": _MARKETING, "admin": _ADMIN}
_SIMULATIONS = {"marketing-campaigns": ["marketing"], "admin-campaigns": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Marketing campaigns', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
