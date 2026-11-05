"""What's new: move the Aircall phone, numbers with their country code, no CFO persona, and editing while viewing as (P0, 4 Nov).

Revision ID: 285
Revises: 290
Create Date: 2026-11-04

No schema change: a What's new row only. The rules are gtm/modules/calls/dock/dockPosition (frontend), gtm/modules/prospects/phones.py
and persona.py, and gtm/platform/view_as.py. Rewriting the numbers saved before this is gtm/tools/normalise_phones.py, on Rakesh's word.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "285"
down_revision = "290"
branch_labels = None
depends_on = None

VERSION = "v4.35-p0-set"
_DOCK = "Drag the Aircall phone anywhere: by its button, or by the top of the open phone. It stays where you leave it, on every computer you use."
_NUMBERS = "Phone numbers are saved with their country code (+1, +91…), read from the number, where the person is, or the account's headquarters."
_CFO = "Finance titles (CFO, VP Finance) are no longer an Economic Buyer persona. Beacon doesn't target them."
_REP = f"{_DOCK} {_NUMBERS} {_CFO}"
_ADMIN = f"{_NUMBERS} {_CFO} View as stays read-only for admins; only Rakesh can make changes while viewing as someone, and each one is in the access log."
_NOTES = {"ae": _REP, "sdr": _REP, "admin": _ADMIN}
_SIMULATIONS = {"rep-aircall-dock": ["ae", "sdr"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Move the Aircall phone, numbers with country codes', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 4), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
