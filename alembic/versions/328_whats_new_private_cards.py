"""What's new v4.47-private: a meeting card or a count that came from a mailbox that isn't synced is gone too (5 Nov).

Revision ID: 328
Revises: 321
Create Date: 2026-11-05

No schema change: adds one sentence to the v4.47-private row (321). The Meetings cards on a prospect, account or deal page
and the Sequence tab's counts follow the same read-time rule (gtm.modules.mailboxes.privacy). Deploy re-points this
at the head when it merges.
"""
import json

import sqlalchemy as sa
from alembic import op

revision = "328"
down_revision = "321"
branch_labels = None
depends_on = None

VERSION = "v4.47-private"
_MORE = " The meeting cards on a person's, account's or deal's page, and the Outreach counts, leave them out too."
_PERSONAS = ("ae", "sdr", "admin", "annie", "partner")


def upgrade() -> None:
    bind = op.get_bind()
    row = bind.execute(sa.text("SELECT notes_by_persona FROM release WHERE version = :v"), {"v": VERSION}).scalar()
    if not isinstance(row, dict):
        return
    notes = {who: (text if _MORE in text else text + _MORE) for who, text in row.items() if who in _PERSONAS and isinstance(text, str)}
    bind.execute(sa.text("UPDATE release SET notes_by_persona = COALESCE(notes_by_persona, '{}'::jsonb) || CAST(:notes AS jsonb) WHERE version = :v"), {"notes": json.dumps(notes), "v": VERSION})


def downgrade() -> None:
    bind = op.get_bind()
    row = bind.execute(sa.text("SELECT notes_by_persona FROM release WHERE version = :v"), {"v": VERSION}).scalar()
    if isinstance(row, dict):
        notes = {who: text.replace(_MORE, "") for who, text in row.items() if isinstance(text, str)}
        bind.execute(sa.text("UPDATE release SET notes_by_persona = COALESCE(notes_by_persona, '{}'::jsonb) || CAST(:notes AS jsonb) WHERE version = :v"), {"notes": json.dumps(notes), "v": VERSION})
