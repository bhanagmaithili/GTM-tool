"""What's new: Zippy adds FAQ suggestions (9 Nov).

Revision ID: 366
Revises: 365
Create Date: 2026-11-09

No schema change: a What's new row only. Number from Deploy's file.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "366"
down_revision = "365"
branch_labels = None
depends_on = None

VERSION = "v4.70-zippyfaq"
_REP = "Zippy can now add to the FAQ suggestions. Paste a client's question and how it was answered, forward an email, or attach a sheet and say \"add this to FAQs\". Zippy takes out names, companies, links, emails and figures, joins questions that are already waiting, and tells you what it added, joined and left out, and why. If a question has no answer in what you gave it, it is added marked NEEDS ANSWER. Adding more than ten at once shows you the list first and waits for your yes. An admin still reviews everything on Settings → FAQs: Zippy can never approve one."
_ADMIN = _REP + " Each suggestion Zippy adds shows who asked and that it came through Zippy. One marked NEEDS ANSWER has to be written before it can be accepted."
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _ADMIN}
_SIMULATIONS = {"rep-zippy-faqs": ["ae", "sdr", "partner"], "admin-zippy-faqs": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Zippy and FAQs', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 9), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
