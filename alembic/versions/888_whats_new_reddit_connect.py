"""What's new: Connect Reddit on the Reddit Ads card (18 Nov).

Revision ID: 888
Revises: 887
Create Date: 2026-11-18

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train. Idempotent.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "888"
down_revision = "887"
branch_labels = None
depends_on = None

VERSION = "v5.99-redditconn"
_NOTES = {
    "admin": "Settings > Integrations > Reddit Ads has a Connect Reddit button. After you save the Reddit client id and secret, it takes you to Reddit to approve read-only access to the ad reports, and the login is saved sealed for you: no refresh token to find or paste. It never changes or posts anything on Reddit, and the switch stays Off. It works only after Reddit has approved API access and the app has the redirect address registered.",
}
_SIMULATIONS = {"admin-reddit-connect": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Connect Reddit', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {
            "id": uuid.uuid4(),
            "version": VERSION,
            "at": datetime(2026, 11, 18),
            "notes": json.dumps(_NOTES),
            "ids": json.dumps(list(_SIMULATIONS)),
            "personas": json.dumps(_SIMULATIONS),
        },
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
