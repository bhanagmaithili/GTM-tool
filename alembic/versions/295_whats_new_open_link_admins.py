"""What's new v4.38-open-link: the note for admins and Annie, who saw its title with no text (5 Nov). 293 itself isn't edited.

Revision ID: 295
Revises: 293
Create Date: 2026-11-05

No schema change: adds to one What's new row.
"""
import json

import sqlalchemy as sa
from alembic import op

revision = "295"
down_revision = "293"
branch_labels = None
depends_on = None

VERSION = "v4.38-open-link"
_ADMIN = (
    "Reps' LinkedIn Send manually is now Open link: it copies the message and opens the profile, and the card stays where it is until "
    "the rep presses Mark sent. A Mark sent that Watchtower doesn't check within 48 hours counts as sent, logged as \"not checked by "
    "Watchtower within 48 hours\". On Settings > Agents & Workflows, each paused rep now shows why and until when, with Watchtower's own words."
)
_ADDED = {"admin": _ADMIN, "annie": _ADMIN}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text("UPDATE release SET notes_by_persona = COALESCE(notes_by_persona, '{}'::jsonb) || CAST(:notes AS jsonb) WHERE version = :version"),
        {"notes": json.dumps(_ADDED), "version": VERSION},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("UPDATE release SET notes_by_persona = notes_by_persona - 'admin' - 'annie' WHERE version = :version"), {"version": VERSION})
