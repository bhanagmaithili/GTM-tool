"""Test mode for the LinkedIn flow (spec 47.9 B10): test posts can be put away in one click.

Revision ID: 242
Revises: 241
Create Date: 2026-11-03

One nullable column. Nothing is deleted when test data is archived, so a test post keeps its row and says when it was put away.
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "242"
down_revision = "241"
branch_labels = None
depends_on = None


_TEST = " Test mode, at the foot of the watch list card, adds a known set of posts, marked and kept out of real lists, the digest and alerts, and puts them all away in one click."


def upgrade() -> None:
    op.get_bind().execute(
        sa.text("UPDATE release SET notes_by_persona = jsonb_set(notes_by_persona, '{admin}', to_jsonb((notes_by_persona->>'admin') || CAST(:more AS text))) WHERE version = 'v4.3-watch-list' AND notes_by_persona ? 'admin'"), {"more": _TEST}
    )
    op.add_column("linkedin_post", sa.Column("archived_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.get_bind().execute(sa.text("UPDATE release SET notes_by_persona = jsonb_set(notes_by_persona, '{admin}', to_jsonb(replace(notes_by_persona->>'admin', CAST(:more AS text), ''))) WHERE version = 'v4.3-watch-list' AND notes_by_persona ? 'admin'"), {"more": _TEST})
    op.drop_column("linkedin_post", "archived_at")
