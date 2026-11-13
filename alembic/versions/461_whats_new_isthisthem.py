"""What's new: the "Is this them?" question moves into Review & send and shows both sides (13 Nov).

Revision ID: 461
Revises: 460
Create Date: 2026-11-13

No schema change: a What's new row only. 460/461 are placeholders; Build renumbers.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "461"
down_revision = "460"
branch_labels = None
depends_on = None

VERSION = "v5.02-isthem"
_REP = "The 'Is this them?' question now lives in Review & send, in the Watchtower section, instead of a banner at the top and the LinkedIn catch-up card in Settings (which now just says how many people are waiting). Each card shows what Watchtower read on LinkedIn (name, headline, company, what it saw and when, and the LinkedIn page when it is a public one) next to who in the CRM we think it is (with links to their CRM page and LinkedIn), and asks: Are you okay with it? Yes or No. A person's name now opens their page in a new tab, and a small LinkedIn icon next to it opens their LinkedIn profile."
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP}
_SIMULATIONS = {"rep-is-this-them": ["ae", "sdr", "partner"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Is this them? moves into Review & send', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 13), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
