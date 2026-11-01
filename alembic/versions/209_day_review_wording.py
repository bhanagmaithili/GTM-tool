"""The What's new note for admins says what the Day review lists now.

Revision ID: 209
Revises: 208
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "209"
down_revision = "208"
branch_labels = None
depends_on = None

OLD = "Settings has Prompts with versions, Beacon facts and the Sales Library. The Day review lists every slowing and stalled deal."
NEW = "Settings has Prompts with versions, Beacon facts and the Sales Library. The Day review lists every deal cooling, being chased or gone quiet."
SWAP = sa.text("UPDATE release SET notes_by_persona = jsonb_set(notes_by_persona, '{admin}', to_jsonb(CAST(:to AS text))) WHERE notes_by_persona->>'admin' = :was")


def upgrade() -> None:
    op.get_bind().execute(SWAP, {"to": NEW, "was": OLD})


def downgrade() -> None:
    op.get_bind().execute(SWAP, {"to": OLD, "was": NEW})
