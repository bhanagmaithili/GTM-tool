"""What's new: admins can map a call-to-action button name to a real https page (18 Nov).

Revision ID: 897
Revises: 896
Create Date: 2026-11-18

No schema change: a What's new row only. The number and the down revision are placeholders until Build renumbers this onto its train (it chains from 896, the head on the tip this was cut from). Idempotent. Admin only; no address is set by this note, the box starts empty.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "897"
down_revision = "896"
branch_labels = None
depends_on = None

VERSION = "v5.99-ctalinks"
_ADMIN = (
    "CTA link names: you can now map a call-to-action button name (like demo_request) to a real https page. The agent's draft names a button, not an address, "
    "so until you set a link the call to action stays plain words on the page. The box is called 'Link for CTA button names' and is in Marketing > Publish slots (on each Framer row), "
    "and in Settings > Integrations > Framer publishing (the same box). Type one JSON object: each key is a button name, each value a full https:// address. "
    "The box says in plain words what is wrong before you save (not valid JSON, an address that is not https, an empty name), and a wrong entry cannot be saved. "
    "It starts empty, so nothing changes until you fill it in, and it is not a secret. When a link is set and the call to action's sentence is already in the page, that sentence becomes the link instead of being repeated."
)
_NOTES = {"admin": _ADMIN}
_SIMULATIONS = {"admin-cta-link-names": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'CTA link names', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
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
