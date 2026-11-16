"""What's new: the employee share kit (staff page, own tracked link, I shared it, Post to Chat, sequence step).

Revision ID: 836
Revises: 835
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "836"
down_revision = "835"
branch_labels = None
depends_on = None

VERSION = "v5.51-mktshare"
_NOTES = {
    "ae": "New under Tools: Share kit. Approved posts from Marketing with a Copy button, and a link that is yours alone (it carries your name so Marketing can see what your sharing brings in). Copy the text and your link, post it from your own profile, then press I shared it. You can only read and copy; nothing is posted for you.",
    "sdr": "New under Tools: Share kit. Approved posts from Marketing with a Copy button, and a link that is yours alone (it carries your name so Marketing can see what your sharing brings in). Copy the text and your link, post it from your own profile, then press I shared it. You can only read and copy; nothing is posted for you.",
    "marketing": "New in the Marketing menu: Share kit. Add an approved piece to the kit and staff get its text with their own tracked link. Post to Chat sends the kit to the Chat space an admin named (it only posts when you press it). The page counts copies and I shared it by team. A content sequence can now have a Share kit step that makes the task to do this.",
    "admin": "Share kit adds one setting: on the Share kit page, name the Chat space the kit is posted to (a space from Settings > Notifications). Nothing posts when you save it, and outside production only allowlisted spaces hear anything. Content sequences have a new Share kit step.",
}
_SIMULATIONS = {"rep-share-kit": ["ae", "sdr"], "marketing-share-kit": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Share kit', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
