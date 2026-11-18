"""What's new: the Checker in plain words, readable drafts behind an admin switch, Framer publishing switches (18 Nov).

Revision ID: 880
Revises: 879
Create Date: 2026-11-18

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train. Idempotent.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "880"
down_revision = "879"
branch_labels = None
depends_on = None

VERSION = "v5.99-readdraft"
_BASE = "The Checker panel in Review & send now starts with a short summary, then one row for each problem: where it is, what is wrong, the quoted words and how to fix it. Checks that passed are folded away. Checks only advise; nothing is sent or posted. Page, comparison and article drafts can also open as the page they will be (the headline, the answer first, each section, the questions and answers, the call to action and the search result), with an Edit tab to change the words in plain fields; this is off until an admin switches on Readable drafts in Settings, Sequences."
_NOTES = {
    "marketing": _BASE + " Until an admin switches Readable drafts on you see no preview or Edit tab; the Checker rows are already live.",
    "marketing_head": _BASE + " Until an admin switches Readable drafts on there is no preview or Edit tab when you review or approve a draft; the Checker rows are already live.",
    "admin": _BASE + " Readable drafts is yours to switch on: Settings, Sequences, Readable drafts (off by default; turning it on asks you first). Also new for you: under Settings, Integrations, a Framer publishing card has three switches (Framer pages, comparison pages and blog articles). All start off; while one is off an approved page is never sent to Framer, and turning one on asks you first. When it is on, an approved piece becomes a draft in Framer and a person makes it live there.",
}
_SIMULATIONS = {"marketing-readable-drafts": ["marketing", "marketing_head"], "admin-readable-drafts-switch": ["admin"], "marketing-framer-publishing": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Readable drafts', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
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
