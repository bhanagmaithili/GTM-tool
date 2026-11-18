"""What's new: a sequence an agent drafts asks for its sales motion and persona when it is approved (18 Nov), admins get a switch for the readable drafts view, and house style and channel writing guidelines go with each draft.

Revision ID: 881
Revises: 878
Create Date: 2026-11-18

No schema change: a What's new row only. The number and the parent are placeholders until Build renumbers it onto its train. Idempotent.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "881"
down_revision = "878"
branch_labels = None
depends_on = None

VERSION = "v5.99-seqmotion"
_BASE = "When a content sequence has a Draft step that an agent writes, it now needs two things before it can be approved: which sales motion it serves (M1 Enterprise, M2 Mid-market & SMB, M3 SI partners, M4 Support automation or M5 Partners) and who the content is for. Without them the agent would wait with a 'Set a motion' note instead of drafting, so the approval screen asks for both."
_NOTES = {
    "marketing": _BASE + " If you own a sequence, you can write them in its Audience and Motion boxes ahead of time; the approver can still fill them in when they approve. A sequence a person drafts doesn't need either. If you own a channel, its Writing guidelines box in Channel settings is yours to fill in.",
    "marketing_head": _BASE + " On a sequence waiting for you, pick the motion and type the persona above Approve. Approve stays greyed out until both are filled, and your answer is saved with the approval. As head of marketing you can also edit the Writing guidelines box in Channel settings (sent with each draft once an admin switches it on).",
    "admin": _BASE + " You can approve with them filled in on the approval screen. Nothing to switch on: it only stops an approval that would leave the agent unable to start. Sequences that are already approved are untouched. Also new for you: Readable drafts switch in Sequences settings: admins can now turn on the preview-and-edit view of page drafts (off by default, asks first). House style (Sequences settings) and per-channel Writing guidelines (Channel settings) are now sent with each draft so the agent writes in your voice; facts, permissions and claims stay hard limits. Off until an admin switches it on. You see the House style box and its switch in Sequences settings.",
}
_SIMULATIONS = {"marketing-sequence-approval": ["marketing", "marketing_head", "admin"], "marketing-readable-drafts-switch": ["admin"], "marketing-writing-guidelines": ["admin", "marketing_head", "marketing"]}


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


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
