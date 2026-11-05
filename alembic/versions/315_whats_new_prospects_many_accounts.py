"""What's new: the Prospects search takes several accounts at once (Rakesh, 5 Nov).

Revision ID: 315
Revises: 310 (Deploy re-chains it behind the other open migrations)
Create Date: 2026-11-05

No schema change: a What's new row only. The rule is prospects/search.py (terms_of) and Start calling over the whole result.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "315"
down_revision = "310"
branch_labels = None
depends_on = None

VERSION = "v4.40-multisearch"
_REP = (
    "Prospects search now takes several accounts at once: separate them with commas, semicolons or new lines (Coupa, Docebo, LabVantage). "
    "You get everyone at all of them, with a chip for each that you can take out, and the link keeps the search. Start calling goes down "
    "everyone found, not only the page you see, and Export and select all use the whole result."
)
_NOTES = {"ae": _REP, "sdr": _REP}
_SIMULATIONS = {"rep-prospects-many-accounts": ["ae", "sdr"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Search several accounts at once', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 5), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
