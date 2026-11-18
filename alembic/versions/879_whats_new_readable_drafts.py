"""What's new: drafts open as a readable page with the Checker in plain words (18 Nov).

Revision ID: 879
Revises: 878
Create Date: 2026-11-18

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train. Idempotent.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "879"
down_revision = "878"
branch_labels = None
depends_on = None

VERSION = "v5.99-readdraft"
_BASE = "A page, comparison or article draft now opens in Review & send as the page it will be: the headline, the answer first, each section, the questions and answers, the call to action and how it looks in a search result. Switch to Edit to change the words in plain fields, section by section; the original draft is kept. The Checker panel starts with a short summary, then one row for each problem with where it is, what is wrong, the quoted words and how to fix it. Checks that passed are folded away. Checks only advise; nothing is sent or posted."
_NOTES = {
    "marketing": _BASE + " Anyone who can edit a draft can use Edit; others read the preview.",
    "marketing_head": _BASE + " You see the same preview and Checker rows when you review or approve a draft.",
    "admin": _BASE + " Nothing to switch on for this: it applies to every channel. Also new for you: under Settings, Integrations, a Framer publishing card has three switches (Framer pages, comparison pages and blog articles). All start off; while one is off an approved page is never sent to Framer, and turning one on asks you first. When it is on, an approved piece becomes a draft in Framer and a person makes it live there.",
}
_SIMULATIONS = {"marketing-readable-drafts": ["marketing", "marketing_head", "admin"], "marketing-framer-publishing": ["admin"]}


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
