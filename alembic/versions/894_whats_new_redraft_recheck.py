"""What's new: Re-check in the Checker panel and Redraft this period (18 Nov); also corrects where the Readable drafts switch is.

Revision ID: 894
Revises: 882
Create Date: 2026-11-18

No schema change: a What's new row, plus an idempotent UPDATE of the 880 row's text (the Readable drafts switch is on Marketing, Sequences, not in Settings; the G migration carries the same
UPDATE, and running both is harmless). The number is a placeholder until Build renumbers it onto its train. Idempotent.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "894"
down_revision = "882"
branch_labels = None
depends_on = None

VERSION = "v5.99-redraft"
_RECHECK = "Re-check: after you edit a draft, press Re-check in the Checker panel in Review & send to run the Checker again on your new words. It asks first, because it is a paid run, and the new verdict shows when it lands, with a line in History. Checks that passed are listed in the panel, folded away."
_REDRAFT = "Redraft this period: when the agent has drafted a period and the piece is still a draft with its author, its owner or an admin can press Redraft this period on the run in Marketing, Sequences. It asks first (a second paid Studio run), the new draft replaces the old one in the same piece, and the old draft stays in History. It is not available while the piece is in review or approved, or while a draft is already being made."
_NOTES = {
    "marketing": _RECHECK + " " + _REDRAFT.replace("its owner or an admin can press", "the sequence's owner or an admin can press"),
    "marketing_head": _RECHECK + " When you review a draft that was redrafted, the earlier draft is in its History.",
    "admin": _RECHECK + " " + _REDRAFT,
}
_SIMULATIONS = {"marketing-recheck-redraft": ["marketing", "marketing_head"], "admin-recheck-redraft": ["admin"]}

_FIX_880 = ("this is off until an admin switches on Readable drafts in Settings, Sequences.", "this is off until an admin switches on Readable drafts on the Marketing Sequences page (Marketing, Sequences, in the settings at the top).")
_FIX_880_ADMIN = ("Settings, Sequences, Readable drafts (off by default;", "Marketing, Sequences, Readable drafts in the settings at the top (off by default;")


def upgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Redraft, recheck', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 18), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )
    row = bind.execute(sa.text("SELECT notes_by_persona FROM release WHERE version = 'v5.99-readdraft'")).first()
    if row is None:
        return
    notes = row[0] if isinstance(row[0], dict) else json.loads(row[0])
    fixed = {persona: text.replace(*_FIX_880).replace(*_FIX_880_ADMIN) for persona, text in notes.items() if isinstance(text, str)}
    if fixed != notes:  # only an 880 row that still has the old wording is touched; running this twice changes nothing
        bind.execute(sa.text("UPDATE release SET notes_by_persona = CAST(:notes AS jsonb) WHERE version = 'v5.99-readdraft'"), {"notes": json.dumps({**notes, **fixed})})


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
