"""What's new: the note for choosing who a nudge goes to also says unsubscribed people are marked (13 Nov).

Revision ID: 457
Revises: 456
Create Date: 2026-11-13

Writes an existing row: the release row v4.93-recipients (shipped in 452) gets its note updated, as My Day's 423 did for 420's. 452 stays exactly as shipped.
Number and parent from Build (the queue's last).
"""
import json

import sqlalchemy as sa
from alembic import op

revision = "457"
down_revision = "456"
branch_labels = None
depends_on = None

VERSION = "v4.93-recipients"
_EXTRA = " Someone who has unsubscribed from outreach is marked 'Unsubscribed from outreach' but can still be picked, since this is a one-to-one email about their deal."
_ANCHOR = "is shown greyed out with the reason."
_PERSONAS = ("ae", "sdr", "partner", "admin")


def _change(transform) -> None:
    connection = op.get_bind()
    row = connection.execute(sa.text("SELECT notes_by_persona FROM release WHERE version = :v"), {"v": VERSION}).first()
    if row is None:
        return
    notes = dict(row[0] or {})
    for persona in _PERSONAS:
        if isinstance(notes.get(persona), str):
            notes[persona] = transform(notes[persona])
    connection.execute(sa.text("UPDATE release SET notes_by_persona = CAST(:n AS jsonb) WHERE version = :v"), {"n": json.dumps(notes), "v": VERSION})


def upgrade() -> None:
    _change(lambda text: text if _EXTRA in text else text.replace(_ANCHOR, _ANCHOR + _EXTRA, 1))


def downgrade() -> None:
    _change(lambda text: text.replace(_EXTRA, "", 1))
