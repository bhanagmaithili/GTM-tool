"""What's new: the review ask switches and review links can be set on the Advocacy asks page (#40 / #6).

Revision ID: 814
Revises: 813
Create Date: 2026-11-17

No schema change: a What's new row only. The number and the parent are placeholders until Build renumbers and chains it.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "814"
down_revision = "813"
branch_labels = None
depends_on = None

VERSION = "v5.85-reviewsets"
_NOTES = {
    "marketing": "The Advocacy asks page has a Review ask settings card: whether the monthly check drafts review asks, whether sending is on, whether Studio writes the wording, the review page on G2, Capterra and Gartner (with the tracked link a customer would get), and the standard wording. Only an admin can change them; everyone in Marketing can read them. Nothing is sent from this card.",
    "admin": "Review ask settings are now on the Advocacy asks page: the monthly check, sending (it asks you to confirm: external sends are held until Rakesh approves) and agent wording, the three review links with their tracked-link preview, and the standard wording. Before this they could only be set through the API.",
}
_SIMULATIONS = {"marketing-review-ask-settings": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Review ask settings', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
