"""What's new: a sequence an agent drafts asks for its sales motion and persona when it is approved (18 Nov), and house style and channel writing guidelines go with each draft.

Revision ID: 881
Revises: 880
Create Date: 2026-11-18

No schema change: a What's new row only. The number and the parent are placeholders until Build renumbers it onto its train. Idempotent.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "881"
down_revision = "880"
branch_labels = None
depends_on = None

VERSION = "v5.99-seqmotion"
_BASE = "When a content sequence has a Draft step that an agent writes, it now needs two things before it can be approved: which sales motion it serves (M1 Enterprise, M2 Mid-market & SMB, M3 SI partners, M4 Support automation or M5 Partners) and who the content is for. Without them the agent would wait with a 'Set a motion' note instead of drafting, so the approval screen asks for both."
_NOTES = {
    "marketing": _BASE + " If you own a sequence, you can write them in its Audience and Motion boxes ahead of time; the approver can still fill them in when they approve. A sequence a person drafts doesn't need either. If you own a channel, its Writing guidelines box is yours to fill in: Marketing, Backlog, pick your channel, then the Channel settings button in its header.",
    "marketing_head": _BASE + " On a sequence waiting for you, pick the motion and type the persona above Approve. Approve stays greyed out until both are filled, and your answer is saved with the approval. As head of marketing you can also edit the Writing guidelines box: Marketing, Backlog, pick a channel, then the Channel settings button in its header (the guidelines are sent with each draft once an admin switches it on).",
    "admin": _BASE + " You can approve with them filled in on the approval screen. Nothing to switch on: it only stops an approval that would leave the agent unable to start. Sequences that are already approved are untouched. Also new for you: House style (on Marketing, Sequences) and per-channel Writing guidelines (Channel settings, from a channel's header on Marketing, Backlog) are now sent with each draft so the agent writes in your voice; facts, permissions and claims stay hard limits. Off until an admin switches it on. You see the House style card at the top of Marketing, Sequences, with the switch that sends it under it.",
}
_SIMULATIONS = {"marketing-sequence-approval": ["marketing", "marketing_head", "admin"], "marketing-writing-guidelines": ["admin", "marketing_head", "marketing"]}


# The 880 row named the wrong place for the Readable drafts switch ("Settings, Sequences"); it is on the Marketing Sequences page, in the admin settings area at the top. Only that row's text is changed; nothing happens if the row is absent or already says it.
_FIXES = (
    ("switches on Readable drafts in Settings, Sequences.", "switches on Readable drafts on Marketing, Sequences (the admin settings area at the top of the page)."),
    ("Readable drafts is yours to switch on: Settings, Sequences, Readable drafts (off by default; turning it on asks you first).", "Readable drafts is yours to switch on: Marketing, Sequences, in the admin settings area at the top of the page (off by default; turning it on asks you first)."),
)


def _fix_880_text() -> None:
    bind = op.get_bind()
    for old, new in _FIXES:
        bind.execute(
            sa.text("UPDATE release SET notes_by_persona = CAST(replace(CAST(notes_by_persona AS text), :old, :new) AS jsonb) WHERE version = 'v5.99-readdraft' AND CAST(notes_by_persona AS text) LIKE '%' || :old || '%'"),
            {"old": old, "new": new},
        )


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Sequence setup', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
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
    _fix_880_text()


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
