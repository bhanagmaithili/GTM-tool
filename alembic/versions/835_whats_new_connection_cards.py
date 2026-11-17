"""What's new: connection cards for LinkedIn page and ads, Reddit ads, Google Ads and YouTube (all OFF).

Revision ID: 828
Revises: 834
Create Date: 2026-11-18

No schema change: a What's new row only. Number 835 follows 834 on train 362; Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "835"
down_revision = "834"
branch_labels = None
depends_on = None

VERSION = "v5.72-connects"
_NOTES = {"admin": "Settings > Integrations has a LinkedIn (company page) card. It needs the LinkedIn app client id, client secret and refresh token, and the page id (91181359) from the admin, plus LinkedIn's Community Management API approval. It is OFF: nothing is contacted until a key is saved and the switch is on. Then Test connection and Dry run show what it would read, and it reads followers, visitors and post statistics once a day into the Be there numbers. Read only: nothing is created or changed there. Settings > Integrations has a LinkedIn (ads) card. It needs the LinkedIn app client id, client secret and refresh token, and the ad account id from the admin, plus LinkedIn's Advertising API approval. It is OFF: nothing is contacted until a key is saved and the switch is on. Then Test connection and Dry run show what it would read, and it reads yesterday's ad spend, impressions and clicks once a day into the Campaigns numbers. Read only: nothing is created or changed there. Settings > Integrations has a Reddit (ads) card. It needs the Reddit app client id, client secret and refresh token, and the ad account id from the admin, plus Reddit's Ads API access approval. It is OFF: nothing is contacted until a key is saved and the switch is on. Then Test connection and Dry run show what it would read, and it reads yesterday's ad spend, impressions and clicks once a day into the ads numbers. Read only: nothing is created or changed there. Settings > Integrations has a Google Ads card. It needs the developer token, OAuth client id and secret, refresh token, customer id and manager (login) customer id from the admin, plus Google's developer token approval. It is OFF: nothing is contacted until a key is saved and the switch is on. Then Test connection and Dry run show what it would read, and it reads yesterday's spend, impressions and clicks once a day into the Google Ads numbers. Read only: nothing is created or changed there. Settings > Integrations has a YouTube (channel) card. It needs the Google OAuth client id and secret, the channel owner's refresh token, and the channel id from the admin, plus the channel owner's consent. It is OFF: nothing is contacted until a key is saved and the switch is on. Then Test connection and Dry run show what it would read, and it reads last week's views, watch time, subscribers gained and likes every Tuesday into the Video numbers. Read only: nothing is created or changed there."}
_SIMULATIONS = {"admin-linkedin-page-card": ["admin"], "admin-linkedin-ads-card": ["admin"], "admin-reddit-ads-card": ["admin"], "admin-google-ads-card": ["admin"], "admin-youtube-card": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Connection cards', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {
            "id": uuid.uuid4(),
            "version": VERSION,
            "at": datetime(2026, 11, 17),
            "notes": json.dumps(_NOTES),
            "ids": json.dumps(list(_SIMULATIONS)),
            "personas": json.dumps(_SIMULATIONS),
        },
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
