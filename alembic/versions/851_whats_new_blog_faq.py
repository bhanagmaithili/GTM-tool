"""What's new: Blog articles are drafted by the content pipeline and their FAQ is ready for the website (Row 3, 18 Nov).

Revision ID: 851
Revises: 850
Create Date: 2026-11-18

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "851"
down_revision = "850"
branch_labels = None
depends_on = None

VERSION = "v5.63-blogfaq"
_NOTES = {
    "admin": "Blog articles: when agent drafting is switched on, a new sequence made from the Blog articles template has its Draft step done by the content pipeline (approved facts and the Checker). Off, a person writes it, as before. An article's '## FAQ' section is also read as up to five questions and answers and shown on the piece as 'FAQ for the website'. Nothing is posted or sent.",
    "marketing": "On an article, the questions and answers under your '## FAQ' heading now show on the piece as 'FAQ for the website' (up to five), ready for the website. Your text is not changed. Blog sequences can use the content pipeline for the draft once the admin switches agent drafting on.",
}
_SIMULATIONS = {"marketing-blog-faq": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Blog FAQ', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 18), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
